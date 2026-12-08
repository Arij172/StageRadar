import asyncio
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from modeles import Bourse, OffreStage

# Timeout HTTP unique pour les requêtes réseau 
TIMEOUT_HTTP = 6.0

# Mots-clés de région et domaine injectés automatiquement depuis nom_source
MOTS_CLES_CONTEXTE = (
    ("france", "France Paris"),
    ("belgique", "Belgique Brussels Bruxelles"),
    ("belgium", "Belgique Belgium Brussels"),
    ("suisse", "Suisse Switzerland Zurich Geneve"),
    ("switzerland", "Suisse Switzerland Zurich"),
    ("algerie", "Algerie Algeria Alger"),
    ("algeria", "Algerie Algeria Alger"),
    ("tunisie", "Tunisie Tunisia"),
    ("middleeast", "Middle East UAE Dubai Gulf"),
    ("dubai", "Middle East UAE Dubai"),
    ("gulf", "Middle East UAE Dubai Gulf"),
    ("egypt", "Egypt Cairo Le Caire"),
    ("cairo", "Egypt Cairo"),
    ("wuzzuf", "Egypt Cairo"),
    ("marketing", "Marketing Growth PR"),
    ("design", "Design UX UI"),
    ("finance", "Finance Audit Legal"),
    ("management", "Management Project"),
    ("rh", "RH HR Ressources Humaines"),
    ("science", "Engineering Science Ingenierie"),
    ("engineering", "Engineering Science Ingenierie"),
    ("python", "Python"),
    ("odoo", "Odoo ERP Python"),
    ("arbeitnow", "Europe Tech"),
    ("remotive", "Remote Tech"),
    ("jobicy", "Remote Tech"),
    ("weworkremotely", "Remote Tech"),
    ("remoteok", "Remote Tech"),
    ("themuse", "Internship Tech"),
    ("campus", "Bourse Campus France Master"),
    ("bourse", "Bourse Master Scholarship"),
    ("scholarship", "Bourse Scholarship International"),
    ("youth", "Bourse Scholarship International"),
    ("afterschool", "Bourse Scholarship Africa International"),
    ("opportunities", "Bourse Scholarship International"),
    ("internship", "Internship Tech"),
    ("web", "Web Development Full-Stack"),
)


def _date_dans_jours(jours: int) -> str:
    return (datetime.now() + timedelta(days=jours)).strftime("%Y-%m-%d")


def _normaliser_titre(titre: str) -> str:
    sans_ponctuation = re.sub(r"[^\w\s]", "", titre.lower())
    return re.sub(r"\s+", " ", sans_ponctuation).strip()


def _extraire_contexte_source(nom_source: str, extra: str = "") -> str:
   
    source_norm = nom_source.replace("_", " ").replace("-", " ")
    cible = f"{source_norm} {extra}".lower()
    tokens = [source_norm]

    for cle, libelle in MOTS_CLES_CONTEXTE:
        if cle in cible:
            tokens.append(libelle)

    if extra.strip():
        tokens.append(extra.strip())

    # Déduplication simple tout en préservant l'ordre
    vus = set()
    resultat = []
    for morceau in " ".join(tokens).split():
        m_low = morceau.lower()
        if m_low not in vus:
            vus.add(m_low)
            resultat.append(morceau)
    return " ".join(resultat)


def _est_source_bourse(nom_source: str, titre: str = "") -> bool:
    cible = f"{nom_source} {titre}".lower()
    return any(
        cle in cible
        for cle in ("campus", "bourse", "scholarship", "youth", "afterschool", "opportunities")
    )


def _extraire_date(valeur_date) -> str:
  
    seuil_non_urgent = datetime.now().date() + timedelta(days=7)

    if isinstance(valeur_date, (int, float)) and valeur_date > 0:
        try:
            dt = datetime.fromtimestamp(valeur_date, tz=timezone.utc)
            limite = dt.date() + timedelta(days=21)
            if limite > seuil_non_urgent:
                return limite.strftime("%Y-%m-%d")
        except (ValueError, OSError, OverflowError):
            pass
        return _date_dans_jours(25)

    if isinstance(valeur_date, str) and valeur_date.strip():
        texte = valeur_date.strip()
        try:
            dt = parsedate_to_datetime(texte)
            limite = dt.date() + timedelta(days=21)
            if limite > seuil_non_urgent:
                return limite.strftime("%Y-%m-%d")
        except (ValueError, TypeError):
            pass
        try:
            dt = datetime.fromisoformat(texte.replace("Z", "+00:00"))
            limite = dt.date() + timedelta(days=21)
            if limite > seuil_non_urgent:
                return limite.strftime("%Y-%m-%d")
        except (ValueError, TypeError):
            pass

    return _date_dans_jours(25)


PREFIXE_DEMO = "[MODE DÉMO - Hors-ligne] "
URL_DEMO = "https://demo-hors-ligne.local/stageradar"


def _generer_fallback_hors_ligne() -> list:
  
    return [
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage PFE Intelligence Artificielle & Python - Paris",
            organisme="TechNova Paris (Démo)",
            date_limite=_date_dans_jours(3),
            url=URL_DEMO,
            domaine="France Paris IA Python PFE",
        ),
        Bourse(
            titre=f"{PREFIXE_DEMO}Bourse d'Excellence Eiffel Master / Ingénieur",
            organisme="Campus France (Démo)",
            date_limite=_date_dans_jours(5),
            url=URL_DEMO,
            pays="France Europe Master Bourse Campus",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage PFE Développeur Odoo ERP & Python - Bruxelles",
            organisme="Brussels ERP Solutions (Démo)",
            date_limite=_date_dans_jours(4),
            url=URL_DEMO,
            domaine="Belgique Brussels Bruxelles Odoo ERP Python PFE",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage Ingénieur Logiciel Python - Genève / Zurich",
            organisme="Helvetia Tech Lab (Démo)",
            date_limite=_date_dans_jours(20),
            url=URL_DEMO,
            domaine="Suisse Switzerland Zurich Geneve Python Engineering",
        ),
        Bourse(
            titre=f"{PREFIXE_DEMO}Bourse d'Excellence Algérie - Campus France & Master",
            organisme="Campus France Algérie (Démo)",
            date_limite=_date_dans_jours(5),
            url=URL_DEMO,
            pays="Algerie Algeria Alger France Master Bourse",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage Développeur Full-Stack Python / React - Alger",
            organisme="AlgerTech Innov (Démo)",
            date_limite=_date_dans_jours(18),
            url=URL_DEMO,
            domaine="Algerie Algeria Alger Python Full-Stack Web",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage Data & Cloud Engineering - Dubaï, UAE",
            organisme="GulfCloud Labs Dubai (Démo)",
            date_limite=_date_dans_jours(15),
            url=URL_DEMO,
            domaine="Middle East UAE Dubai Gulf Data Cloud Engineering",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage UI/UX Design & Multimédia - Le Caire",
            organisme="Nile Creative Studio (Démo)",
            date_limite=_date_dans_jours(22),
            url=URL_DEMO,
            domaine="Egypt Cairo Le Caire UI UX Design Multimedia",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage Marketing Digital, SEO & Growth Hacking",
            organisme="GrowthPulse Agency (Démo)",
            date_limite=_date_dans_jours(18),
            url=URL_DEMO,
            domaine="Marketing Digital Growth Remote",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage Product Design UI/UX & Figma",
            organisme="PixelCraft Studio (Démo)",
            date_limite=_date_dans_jours(22),
            url=URL_DEMO,
            domaine="Design UI UX Figma Remote",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage Finance & Audit International",
            organisme="EuroFin Advisory (Démo)",
            date_limite=_date_dans_jours(16),
            url=URL_DEMO,
            domaine="Finance Audit International Legal",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage Project Management & Coordination Agile",
            organisme="AgileFlow Consulting (Démo)",
            date_limite=_date_dans_jours(19),
            url=URL_DEMO,
            domaine="Management Project Agile",
        ),
        OffreStage(
            titre=f"{PREFIXE_DEMO}Stage Ressources Humaines & Talent Acquisition",
            organisme="PeopleFirst RH (Démo)",
            date_limite=_date_dans_jours(21),
            url=URL_DEMO,
            domaine="RH HR Ressources Humaines Talent",
        ),
    ]


def _parser_json(nom_source: str, url: str, texte_json: str) -> list:
    donnees = json.loads(texte_json)
    if not isinstance(donnees, dict):
        return []

    # Détection du conteneur d'items selon l'API
    elements = (
        donnees.get("data")
        or donnees.get("jobs")
        or donnees.get("results")
        or []
    )
    if not isinstance(elements, list):
        return []

    offres = []
    est_bourse_src = _est_source_bourse(nom_source)

    for item in elements[:15]:
        if not isinstance(item, dict):
            continue

        # Titre (Arbeitnow/Remotive: title, Jobicy: jobTitle, The Muse: name)
        titre = (
            item.get("title")
            or item.get("jobTitle")
            or item.get("name")
            or ""
        ).strip()
        if not titre:
            continue

        # Organisme (Arbeitnow/Remotive: company_name, Jobicy: companyName, The Muse: company.name)
        compagnie = item.get("company")
        organisme = (
            item.get("company_name")
            or item.get("companyName")
            or (compagnie.get("name") if isinstance(compagnie, dict) else "")
            or nom_source
        ).strip()

        # URL (Arbeitnow/Remotive/Jobicy: url, The Muse: refs.landing_page)
        refs = item.get("refs")
        lien = (
            item.get("url")
            or (refs.get("landing_page") if isinstance(refs, dict) else "")
            or url
        ).strip()

        # Date limite estimée (J+25 par défaut si absente ou <= J+7)
        date_brute = (
            item.get("publication_date")
            or item.get("pubDate")
            or item.get("created_at")
            or ""
        )
        date_limite = _extraire_date(date_brute)

        # Métadonnées lieu / catégorie extraites de l'API
        lieux = item.get("locations")
        lieu_muse = (
            " ".join(l.get("name", "") for l in lieux if isinstance(l, dict))
            if isinstance(lieux, list)
            else ""
        )
        cats = item.get("categories")
        cat_muse = (
            " ".join(c.get("name", "") for c in cats if isinstance(c, dict))
            if isinstance(cats, list)
            else ""
        )
        extra_meta = " ".join(
            str(x)
            for x in (
                item.get("location", ""),
                item.get("candidate_required_location", ""),
                item.get("jobGeo", ""),
                item.get("category", ""),
                lieu_muse,
                cat_muse,
            )
            if x
        )
        contexte = _extraire_contexte_source(nom_source, extra_meta)

        if est_bourse_src or "bourse" in titre.lower() or "scholarship" in titre.lower():
            offres.append(
                Bourse(
                    titre=titre,
                    organisme=organisme,
                    date_limite=date_limite,
                    url=lien,
                    pays=contexte,
                )
            )
        else:
            offres.append(
                OffreStage(
                    titre=titre,
                    organisme=organisme,
                    date_limite=date_limite,
                    url=lien,
                    domaine=contexte,
                )
            )

    return offres


def _parser_rss(nom_source: str, url: str, texte_xml: str) -> list:
    racine = ET.fromstring(texte_xml)
    offres = []
    est_bourse_src = _est_source_bourse(nom_source)

    elements = racine.findall(".//item")
    if not elements:
        elements = racine.findall(".//{http://www.w3.org/2005/Atom}entry")

    for elem in elements[:15]:
        titre_node = elem.find("title")
        if titre_node is None:
            titre_node = elem.find("{http://www.w3.org/2005/Atom}title")
        lien_node = elem.find("link")
        if lien_node is None:
            lien_node = elem.find("{http://www.w3.org/2005/Atom}link")
        date_node = elem.find("pubDate")
        if date_node is None:
            date_node = elem.find("{http://www.w3.org/2005/Atom}updated")

        titre = (titre_node.text or "").strip() if titre_node is not None else ""
        if not titre:
            continue

        lien = ""
        if lien_node is not None:
            lien = (lien_node.text or lien_node.attrib.get("href", "")).strip()
        if not lien:
            lien = url

        date_limite = _extraire_date(
            date_node.text if date_node is not None and date_node.text else ""
        )
        contexte = _extraire_contexte_source(nom_source)

        if est_bourse_src or "bourse" in titre.lower() or "scholarship" in titre.lower():
            offres.append(
                Bourse(
                    titre=titre,
                    organisme=nom_source,
                    date_limite=date_limite,
                    url=lien,
                    pays=contexte,
                )
            )
        else:
            offres.append(
                OffreStage(
                    titre=titre,
                    organisme=nom_source,
                    date_limite=date_limite,
                    url=lien,
                    domaine=contexte,
                )
            )

    return offres


def _telecharger_et_parser_source(nom_source: str, url: str) -> list:
  
    requete = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        },
    )
    with urllib.request.urlopen(requete, timeout=TIMEOUT_HTTP) as reponse:
        contenu_brut = reponse.read()

    texte = contenu_brut.decode("utf-8-sig", errors="replace").lstrip()
    texte_low = texte.lower()
    if texte_low.startswith("<!doctype html") or texte_low.startswith("<html"):
        return []

    if texte.startswith("{"):
        return _parser_json(nom_source, url, texte)
    if texte.startswith("<"):
        return _parser_rss(nom_source, url, texte)
    return []


async def interroger_source(
    nom_source: str,
    url: str,
    semaphore: asyncio.Semaphore | None = None,
) -> list:
   
    async def _executer() -> list:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_telecharger_et_parser_source, nom_source, url),
                timeout=7.0,
            )
        except Exception as err:
            print(f"[Collecteur] Source '{nom_source}' ignorée ({type(err).__name__}: {err})")
            return []

    if semaphore is not None:
        async with semaphore:
            return await _executer()
    return await _executer()


async def collecter_toutes_sources(sources: dict) -> tuple[list, dict]:
  
    debut = time.time()
    semaphore = asyncio.Semaphore(8)
    taches = [interroger_source(nom, url, semaphore) for nom, url in sources.items()]
    resultats = await asyncio.gather(*taches, return_exceptions=True)
    temps_collecte = time.time() - debut

    nb_offres_brutes = 0
    offres_uniques = []
    titres_vus = set()

    for lot in resultats:
        if isinstance(lot, Exception) or not isinstance(lot, list):
            continue
        nb_offres_brutes += len(lot)
        for offre in lot:
            cle = _normaliser_titre(offre.Titre)
            if cle and cle not in titres_vus:
                titres_vus.add(cle)
                offres_uniques.append(offre)

    # Activation du mode secours uniquement si 0 offre réelle n'a été collectée
    if len(offres_uniques) == 0:
        print("[Collecteur] 0 offre réelle collectée — activation du mode démo hors-ligne.")
        offres_demo = _generer_fallback_hors_ligne()
        nb_offres_brutes += len(offres_demo)
        for offre in offres_demo:
            cle = _normaliser_titre(offre.Titre)
            if cle and cle not in titres_vus:
                titres_vus.add(cle)
                offres_uniques.append(offre)

    stats = {
        "nb_sources": len(sources),
        "nb_offres_brutes": nb_offres_brutes,
        "nb_offres_uniques": len(offres_uniques),
        "temps_collecte": temps_collecte,
    }
    return offres_uniques, stats


def _interroger_source_sync(nom_source: str, url: str) -> list:
    try:
        return _telecharger_et_parser_source(nom_source, url)
    except Exception as err:
        print(f"[Collecteur] Source '{nom_source}' ignorée ({type(err).__name__}: {err})")
        return []


def executer_benchmark_reel(sources: dict, echantillon: int = 5) -> dict:
  
    sous_sources = dict(list(sources.items())[:echantillon])

    # Boucle séquentielle classique
    debut_seq = time.time()
    nb_offres_seq = 0
    for nom, url in sous_sources.items():
        nb_offres_seq += len(_interroger_source_sync(nom, url))
    temps_seq = time.time() - debut_seq

    #  Collecte asynchrone parallele avec asyncio.gather
    debut_par = time.time()
    offres_par, stats_par = asyncio.run(collecter_toutes_sources(sous_sources))
    temps_par = time.time() - debut_par

    acceleration = (temps_seq / temps_par) if temps_par > 0 else 1.0

    return {
        "echantillon": len(sous_sources),
        "temps_sequentiel": temps_seq,
        "temps_parallele": temps_par,
        "acceleration": acceleration,
        "offres_sequentiel": nb_offres_seq,
        "offres_parallele": len(offres_par),
        "stats_parallele": stats_par,
    }
