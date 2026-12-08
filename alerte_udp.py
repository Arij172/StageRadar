import socket
import threading
from typing import Callable, Optional

DEFAULT_UDP_HOST = "127.0.0.1"
DEFAULT_UDP_PORT = 50001


def formater_message_alerte(meilleure_offre, nouvelle: bool = False) -> str:
    if nouvelle:
        return (
            f"ALERTE NOUVELLE OFFRE ({meilleure_offre.Score} pts) : "
            f"{meilleure_offre.Titre} - {meilleure_offre.Organisme}"
        )
    statut = "URGENT" if meilleure_offre.EstUrgente else "TOP SCORE"
    return (
        f"ALERTE {statut} ({meilleure_offre.Score} pts) : "
        f"{meilleure_offre.Titre} - {meilleure_offre.Organisme}"
    )


def envoyer_alerte_udp(
    meilleure_offre,
    nouvelle: bool = False,
    host: str = DEFAULT_UDP_HOST,
    port: int = DEFAULT_UDP_PORT,
    log_fn: Optional[Callable[[str], object]] = None,
) -> Optional[str]:
    if meilleure_offre.Score < 20:
        return None

    message = formater_message_alerte(meilleure_offre, nouvelle=nouvelle)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock_udp:
        sock_udp.sendto(message.encode("utf-8"), (host, port))
    if log_fn is not None:
        log_fn(f"Alerte UDP envoyée : {message}")
    return message


class EcouteurAlerteUDP:

    def __init__(
        self,
        on_message: Callable[[str], None],
        host: str = DEFAULT_UDP_HOST,
        port: int = DEFAULT_UDP_PORT,
        on_error: Optional[Callable[[OSError], None]] = None,
        buffer_size: int = 4096,
    ) -> None:
        self.host = host
        self.port = port
        self.on_message = on_message
        self.on_error = on_error
        self.buffer_size = buffer_size
        self._stop_event = threading.Event()
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None

    def demarrer(self) -> threading.Thread:
        if self._thread is not None and self._thread.is_alive():
            return self._thread
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._boucle_ecoute, daemon=True)
        self._thread.start()
        return self._thread

    def arreter(self) -> None:
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass

    def _boucle_ecoute(self) -> None:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock_udp:
                self._sock = sock_udp
                sock_udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock_udp.bind((self.host, self.port))
                while not self._stop_event.is_set():
                    try:
                        donnees, _ = sock_udp.recvfrom(self.buffer_size)
                    except OSError:
                        if self._stop_event.is_set():
                            break
                        raise
                    message = donnees.decode("utf-8", errors="ignore").strip()
                    if message:
                        self.on_message(message)
        except OSError as err:
            if not self._stop_event.is_set() and self.on_error is not None:
                self.on_error(err)
        finally:
            self._sock = None
