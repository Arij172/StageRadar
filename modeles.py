
from abc import ABC, abstractmethod
from datetime import datetime


class Opportunite(ABC):

    def __init__(self, titre: str, organisme: str, date_limite: str, url: str):
        self._titre = titre
        self._organisme = organisme
        self._date_limite = date_limite  
        self._url = url
        self._score = 0
        self._urgente = False
        self.explication_score = ""
        self.match_pct = 0
        self.est_nouvelle = False
        self._bonus_urgence()

    @property
    def Titre(self) -> str:
        return self._titre

    @property
    def Organisme(self) -> str:
        return self._organisme

    @property
    def DateLimite(self) -> str:
        return self._date_limite

    @property
    def Url(self) -> str:
        return self._url

    @property
    def Score(self) -> int:
        return self._score

    @property
    def EstUrgente(self) -> bool:
        return self._urgente

    def _bonus_urgence(self) -> int:
       
        try:
            date_cible = datetime.strptime(self._date_limite, "%Y-%m-%d").date()
            aujourdhui = datetime.now().date()
            delta_jours = (date_cible - aujourdhui).days
            if 0 <= delta_jours <= 7:
                self._urgente = True
                return 15
        except (ValueError, TypeError):
            pass

        self._urgente = False
        return 0

    def _calculer_score_base(self, texte: str, mots_cles: list, bonus_pfe: bool = False) -> int:
   
        mots_valides = [mot.strip() for mot in mots_cles if isinstance(mot, str) and mot.strip()]
        mots_trouves = [mot for mot in mots_valides if mot.lower() in texte]
        score_mots = len(mots_trouves) * 10

        if score_mots == 0:
            self._score = 0
            self._urgente = False
            self.match_pct = 0
            self.explication_score = "Aucun mot-clé correspondant"
            return 0

        score = score_mots
        parties = [f"+{score_mots} mots-clés ({', '.join(mots_trouves)})"]

        bonus_urgence = self._bonus_urgence()
        if bonus_urgence > 0:
            score += bonus_urgence
            parties.append("+15 urgence < 7j")

        if bonus_pfe and "pfe" in texte:
            score += 5
            parties.append("+5 PFE")

        self._score = score
        self.explication_score = " | ".join(parties)
        self.match_pct = min(100, max(0, round(len(mots_trouves) * 100 / len(mots_valides))))
        return self._score

    @abstractmethod
    def calculer_pertinence(self, mots_cles: list) -> int:
        raise NotImplementedError

    def __str__(self) -> str:
        statut = "URGENT (<7j)" if self._urgente else "Standard"
        return (
            f"[{self.Score} pts | {statut}] {self._titre} "
            f"- {self._organisme} (limite : {self._date_limite})"
        )


class OffreStage(Opportunite):

    def __init__(
        self,
        titre: str,
        organisme: str,
        date_limite: str,
        url: str,
        domaine: str = "Informatique",
    ):
        super().__init__(titre, organisme, date_limite, url)
        self._domaine = domaine

    @property
    def Domaine(self) -> str:
        return self._domaine

    def calculer_pertinence(self, mots_cles: list) -> int:
     
        texte = f"{self._titre} {self._domaine}".lower()
        return self._calculer_score_base(texte, mots_cles, bonus_pfe=True)


class Bourse(Opportunite):

    def __init__(
        self,
        titre: str,
        organisme: str,
        date_limite: str,
        url: str,
        pays: str = "International",
    ):
        super().__init__(titre, organisme, date_limite, url)
        self._pays = pays

    @property
    def Pays(self) -> str:
        return self._pays

    def calculer_pertinence(self, mots_cles: list) -> int:

        texte = f"{self._titre} {self._pays}".lower()
        return self._calculer_score_base(texte, mots_cles, bonus_pfe=False)
