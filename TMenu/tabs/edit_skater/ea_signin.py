"""ea_signin.py
Headless EA Nation sign-in: RPCN ticket -> Blaze ps3Login -> Blaze token. Taken from the Skate 3 Texture Tool's connection.py (the part TMenu needs)."""
import re
import socket
import ssl
import struct
import sys
import time


# ===========================================================================
# Headless EA Nation sign-in (RPCN ticket -> Blaze ps3Login -> Blaze token)
# ===========================================================================
# ---------------------------------------------------------------- RPCN ----

RPCN_PROTOCOL_VERSION = 34          # from rpcs3/Emu/NP/rpcn_client.cpp (Login/RequestTicket unchanged since 32)
RPCN_HEADER_SIZE = 15               # u8 type, u16 cmd, u32 size, u64 id (LE)
PT_REQUEST, PT_REPLY, PT_NOTIFICATION, PT_SERVER_INFO = 0, 1, 2, 3
CMD_LOGIN, CMD_TERMINATE, CMD_REQUEST_TICKET = 0, 1, 28

RPCN_ERRORS = {
    1: "malformed request", 2: "invalid command", 3: "invalid input",
    4: "request too soon", 5: "login error",
    6: "already logged in (close RPCS3 / any other RPCN session first)",
    7: "invalid npid", 8: "invalid password", 9: "invalid token",
}

# Service IDs must look like XXNNNN-TITLEID9_00; the server parses the title
# id out of it. These are Skate 3's.
SERVICE_IDS = {"us": "UP0006-BLUS30464_00", "eu": "EP0006-BLES00760_00"}


class ToolError(Exception):
    pass


def _recv_exact(sock, n):
    """Recv exact."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ToolError("connection closed by the server")
        buf += chunk
    return bytes(buf)


def _rpcn_send(sock, command, packet_id, data=b""):
    size = RPCN_HEADER_SIZE + len(data)
    sock.sendall(struct.pack("<BHIQ", PT_REQUEST, command, size, packet_id) + data)


def _rpcn_read(sock):
    """Rpcn read."""
    ptype, cmd, size, pid = struct.unpack("<BHIQ", _recv_exact(sock, RPCN_HEADER_SIZE))
    if size < RPCN_HEADER_SIZE:
        raise ToolError("RPCN sent a malformed packet")
    return ptype, cmd, pid, _recv_exact(sock, size - RPCN_HEADER_SIZE)


def _rpcn_wait_reply(sock, command, packet_id):
    """Rpcn wait reply."""
    while True:
        ptype, cmd, pid, data = _rpcn_read(sock)
        if ptype == PT_REPLY and cmd == command and pid == packet_id:
            if not data:
                raise ToolError("empty RPCN reply")
            return data
        # notifications (friend status etc.) and unrelated packets are ignored


def _connect_ipv4(host, port, timeout):
    """RPCS3 only uses IPv4 for RPCN; a dead IPv6 route would otherwise stall us."""
    last = None
    for fam, st, proto, _n, addr in socket.getaddrinfo(host, port, socket.AF_INET,
                                                      socket.SOCK_STREAM):
        try:
            return socket.create_connection(addr, timeout=timeout)
        except OSError as e:
            last = e
    raise last or OSError("no IPv4 address found")


def rpcn_get_ticket(host, port, npid, password, token, service_id, cookie=b"",
                    timeout=15, ignore_version=False, verbose=False, progress=None):
    """Log in to RPCN as the given account and return a signed NP ticket."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    # RPCS3 itself uses TLS 1.2 with verification disabled for RPCN.
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
    except ssl.SSLError:
        pass

    def say(msg):
        """Say."""
        if verbose:
            print("[rpcn] " + msg, file=sys.stderr)
        if progress:
            progress(msg)

    say(f"connecting to {host}:{port} ...")
    try:
        raw = _connect_ipv4(host, port, timeout)
        say("TCP connected, TLS handshake ...")
        raw.settimeout(timeout)
        sock = ctx.wrap_socket(raw, server_hostname=host)
    except (OSError, ssl.SSLError) as e:
        raise ToolError(f"could not connect to RPCN at {host}:{port}: {e}")
    sock.settimeout(timeout)
    say("TLS ok, waiting for server hello ...")

    try:
        # Server announces its protocol version first.
        while True:
            ptype, _cmd, _pid, data = _rpcn_read(sock)
            if ptype == PT_SERVER_INFO:
                break
        version = struct.unpack("<I", data[:4])[0]
        if version != RPCN_PROTOCOL_VERSION and not ignore_version:
            raise ToolError(
                f"RPCN protocol version is {version}, this tool speaks "
                f"{RPCN_PROTOCOL_VERSION}. Re-run with --ignore-version to try anyway "
                "or update the tool from RPCS3's rpcn_client.cpp.")
        say(f"server protocol v{version}, sending login ...")

        # Login: npid\0 password\0 token\0
        login = b"".join(x.encode("utf-8") + b"\0" for x in (npid, password, token))
        _rpcn_send(sock, CMD_LOGIN, 1, login)
        reply = _rpcn_wait_reply(sock, CMD_LOGIN, 1)
        if reply[0] != 0:
            raise ToolError(
                "RPCN login failed: " +
                RPCN_ERRORS.get(reply[0], f"error code {reply[0]}") +
                f" [code {reply[0]}; sent npid {len(npid)} chars, password "
                f"{len(password)} chars, token {len(token)} chars]")
        say("logged in, requesting ticket ...")

        # RequestTicket: service_id\0 u32(cookie_len) cookie
        req = service_id.encode() + b"\0" + struct.pack("<I", len(cookie)) + cookie
        _rpcn_send(sock, CMD_REQUEST_TICKET, 2, req)
        reply = _rpcn_wait_reply(sock, CMD_REQUEST_TICKET, 2)
        if reply[0] != 0:
            raise ToolError("RPCN refused the ticket request: " +
                            RPCN_ERRORS.get(reply[0], f"error code {reply[0]}"))
        (tlen,) = struct.unpack("<I", reply[1:5])
        ticket = reply[5:5 + tlen]
        if len(ticket) != tlen or tlen == 0:
            raise ToolError("RPCN returned a malformed ticket")
        say(f"got ticket ({tlen} bytes)")

        # Log out cleanly so the account is free for RPCS3 again.
        try:
            _rpcn_send(sock, CMD_TERMINATE, 3)
            sock.settimeout(3)
            _rpcn_wait_reply(sock, CMD_TERMINATE, 3)
        except Exception:
            pass
        return ticket
    except socket.timeout:
        raise ToolError("timed out waiting for RPCN to answer (see the last step shown "
                        "above; a firewall/VPN blocking np.rpcs3.net:31313 is the usual cause)")
    finally:
        try:
            sock.close()
        except Exception:
            pass


# --------------------------------------------------------------- Blaze ----
# Wire format mirrors Skate3BlazeServer's Blaze/Tdf code.

COMP_AUTH, COMP_UTIL = 1, 9
UTIL_PING, UTIL_PREAUTH = 2, 7
AUTH_PS3_LOGIN = 200

T_STRUCT, T_STRING, T_BLOB = 0x0, 0x1, 0xB
T_NAMES = {0x2: "i8", 0x3: "u8", 0x4: "i16", 0x5: "u16", 0x6: "i32",
           0x7: "u32", 0x8: "i64", 0x9: "u64"}


def tdf_tag(tag):
    """Tdf tag."""
    v = 0
    for i, c in enumerate(tag):
        v |= (0x20 | (ord(c) & 0x1F)) << ((3 - i) * 6)
    return (v & 0xFFFFFF).to_bytes(3, "big")


def tdf_decode_tag(b):
    """Tdf decode tag."""
    v = int.from_bytes(b, "big")
    out = ""
    for i in range(4):
        val = (v >> ((3 - i) * 6)) & 0x3F
        if val:
            out += chr(0x40 | (val & 0x1F))
    return re.sub(r"[^A-Z]+", "", out)


def vlq(n):
    """Vlq."""
    parts = []
    while n >= 0x40:
        parts.append(n & 0x7F)
        n >>= 7
    groups = [n] + parts[::-1]
    return bytes(g | 0x80 for g in groups[:-1]) + bytes([groups[-1]])


def read_vlq(buf, i):
    """Read vlq."""
    start = i
    while buf[i] & 0x80:
        i += 1
    chunk = buf[start:i + 1]
    value = 0
    for idx, b in enumerate(chunk):
        value = (value << (6 if idx == 0 else 7)) | (b & (0x3F if idx == 0 else 0x7F))
    return value, i + 1


def tdf_header(ttype, length):
    if length <= 0x0E:
        return bytes([(ttype << 4) | length])
    return bytes([(ttype << 4) | 0x0F]) + vlq(length)


def tdf_string(tag, s):
    data = s.encode("latin-1") + b"\0"
    return tdf_tag(tag) + tdf_header(T_STRING, len(data)) + data


def tdf_blob(tag, data):
    return tdf_tag(tag) + tdf_header(T_BLOB, len(data)) + data


def blaze_packet(component, command, msg_id, body=b"", msg_type=0x00):
    return struct.pack(">HHHHBBH", len(body), component, command, 0,
                       msg_type, 0, msg_id) + body


def _parse_value(buf, i):
    """Parse one value starting at its type byte. Returns (value, next_index)."""
    t, n = buf[i] >> 4, buf[i] & 0x0F
    i += 1
    if n == 0x0F:
        n, i = read_vlq(buf, i)
    if t == T_STRUCT:
        return _parse_fields(buf, i, terminated=True)
    if t == T_STRING:
        return buf[i:i + n].decode("latin-1").rstrip("\0"), i + n
    if t == T_BLOB:
        return bytes(buf[i:i + n]), i + n
    if t in T_NAMES:
        return int.from_bytes(buf[i:i + n], "big"), i + n
    raise ValueError(f"unsupported TDF type {t:#x}")


def _parse_fields(buf, i, terminated):
    """Parse fields."""
    fields = {}
    while i < len(buf) and not (terminated and buf[i] == 0):
        tag = tdf_decode_tag(buf[i:i + 3])
        fields[tag], i = _parse_value(buf, i + 3)
    return fields, (i + 1 if terminated else i)


def parse_top_level(body):
    return _parse_fields(body, 0, terminated=False)[0]


def blaze_read(sock):
    head = _recv_exact(sock, 12)
    body_len, comp, cmd, err, mtype, _, mid = struct.unpack(">HHHHBBH", head)
    return comp, cmd, err, mtype, mid, _recv_exact(sock, body_len)


def blaze_login(host, port, ticket, timeout=15, verbose=False, progress=None):
    """Do preAuth + ps3Login. Returns (socket, session dict, ping_interval)."""
    if progress:
        progress(f"connecting to Blaze server {host}:{port} ...")
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except OSError as e:
        raise ToolError(f"could not connect to the Blaze server at {host}:{port}: {e}")
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.settimeout(timeout)

    try:
        # The server only accepts Util/Redirector as the first packet.
        sock.sendall(blaze_packet(COMP_UTIL, UTIL_PREAUTH, 1))
        comp, cmd, err, mtype, mid, body = blaze_read(sock)
        if comp != COMP_UTIL or cmd != UTIL_PREAUTH:
            raise ToolError("unexpected reply to preAuth - is this a Skate 3 Blaze server?")
        m = re.search(rb"pingPeriodInMs\x00[\x00-\x20](\d+)\x00", body)
        ping_ms = int(m.group(1)) if m else 20000
        interval = max(2.0, min(15.0, ping_ms / 1000.0 / 2))
        if verbose:
            print(f"[blaze] preAuth ok, server ping period {ping_ms} ms", file=sys.stderr)

        # MAIL is ignored by the server; TCKT is the RPCN ticket.
        body = tdf_string("MAIL", "") + tdf_blob("TCKT", ticket)
        sock.sendall(blaze_packet(COMP_AUTH, AUTH_PS3_LOGIN, 2, body))

        while True:
            try:
                comp, cmd, err, mtype, mid, body = blaze_read(sock)
            except socket.timeout:
                raise ToolError(
                    "no reply to ps3Login. The server stays silent for banned "
                    "accounts, so check bannedusers.txt on the server.")
            if comp == COMP_AUTH and cmd == AUTH_PS3_LOGIN and mid == 2:
                break

        if mtype == 0x30 or err:
            hint = " (invalid ticket: expired, wrong RPCN key, or bad service id)" \
                if err == 0x6800 else ""
            raise ToolError(f"server rejected login, error {err:#06x}{hint}")

        session = {}
        try:
            fields = parse_top_level(body)
            sess = fields.get("SESS", {})
            session = {
                "token": sess.get("KEY"),
                "blaze_id": sess.get("BUID"),
                "display_name": sess.get("PDTL", {}).get("DSNM"),
            }
        except Exception:
            pass
        if not session.get("token"):
            m = re.search(rb"[0-9a-f]{8}_[0-9a-f]{32}", body)
            if not m:
                raise ToolError("login succeeded but no BlazeToken was found in the reply")
            session["token"] = m.group(0).decode()
        return sock, session, interval
    except Exception:
        sock.close()
        raise




def parse_hostport(s, default_port):
    """Parse hostport."""
    if ":" in s:
        h, p = s.rsplit(":", 1)
        return h, int(p)
    return s, default_port
