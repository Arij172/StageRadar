import socket
import struct


def envoyer_message(sock: socket.socket, data_bytes: bytes) -> None:
    if isinstance(data_bytes, str):
        data_bytes = data_bytes.encode("utf-8")
    entete = struct.pack("!I", len(data_bytes))
    sock.sendall(entete + data_bytes)


def _recvall(sock: socket.socket, taille: int, autoriser_eof_vide: bool = False) -> bytes:
    buf = bytearray()
    while len(buf) < taille:
        chunk = sock.recv(taille - len(buf))
        if not chunk:
            if autoriser_eof_vide and len(buf) == 0:
                return b""
            raise ConnectionError("Connexion TCP interrompue pendant la réception.")
        buf.extend(chunk)
    return bytes(buf)


def recevoir_message(sock: socket.socket) -> bytes:
    entete = _recvall(sock, 4, autoriser_eof_vide=True)
    if not entete:
        return b""
    taille = struct.unpack("!I", entete)[0]
    if taille == 0:
        return b""
    return _recvall(sock, taille, autoriser_eof_vide=False)
