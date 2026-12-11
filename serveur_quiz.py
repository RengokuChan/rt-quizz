import json
import random
import socket
from datetime import datetime

HOST = "127.0.0.1"
PORT = 5000
QUESTIONS_FILE = "questions_rt.json"
SCORES_FILE = "scores.txt"
NB_QUESTIONS = 10
REPONSES_VALIDES = ("A", "B", "C", "D")


# --- 1. Logique métier (sans socket) ---


def charger_questions(fichier: str) -> list[dict]:
    """Charge et vérifie le pool de questions depuis un fichier JSON."""
    with open(fichier, "r", encoding="utf-8") as f:
        questions = json.load(f)

    if not isinstance(questions, list) or len(questions) < NB_QUESTIONS:
        raise ValueError(
            f"Il faut au moins {NB_QUESTIONS} questions dans '{fichier}'."
        )

    for index, item in enumerate(questions, start=1):
        options = item.get("options", {})
        bonne_reponse = str(item.get("answer", "")).upper()
        if (
            "question" not in item
            or not all(cle in options for cle in REPONSES_VALIDES)
            or bonne_reponse not in REPONSES_VALIDES
        ):
            raise ValueError(f"Question #{index} mal formée dans '{fichier}'.")

    return questions


def tirer_questions(pool: list[dict], nb: int = NB_QUESTIONS) -> list[dict]:
    """Sélectionne 'nb' questions distinctes au hasard."""
    return random.sample(pool, nb)


def verifier_reponse(question_data: dict, reponse_joueur: str) -> bool:
    """Compare la réponse saisie (A/B/C/D) à la bonne réponse."""
    return reponse_joueur.strip().upper() == str(question_data["answer"]).upper()


def sauvegarder_score(
    pseudo: str,
    score: int,
    total: int,
    client_ip: str = "127.0.0.1",
    fichier: str = SCORES_FILE,
) -> None:
    """Enregistre le score du joueur dans un fichier texte."""
    horodatage = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ligne = f"{horodatage} | Pseudo: {pseudo} | IP: {client_ip} | Score: {score}/{total}\n"
    with open(fichier, "a", encoding="utf-8") as f:
        f.write(ligne)


# --- 2. Couche socket TCP (encodage, tampon et échange ligne par ligne) ---


def envoyer_ligne(conn: socket.socket, texte: str) -> None:
    """Encode une chaîne en UTF-8 avec '\\n' et l'envoie en totalité."""
    conn.sendall((texte + "\n").encode("utf-8"))


def recevoir_ligne(conn: socket.socket, tampon: bytearray) -> str | None:
    """Lit une ligne terminée par '\\n' depuis le flux TCP sans thread."""
    while b"\n" not in tampon:
        donnees = conn.recv(1024)
        if not donnees:
            # b"" indique la fermeture de la connexion par le client
            return None
        tampon.extend(donnees)

    ligne, _, reste = tampon.partition(b"\n")
    tampon[:] = reste
    return ligne.decode("utf-8").strip()


# --- 3. Déroulement d'une session client ---


def gerer_client(
    conn: socket.socket,
    addr: tuple[str, int],
    pool_questions: list[dict],
) -> None:
    """Exécute le quiz de 10 questions pour un seul client connecté."""
    client_ip = addr[0]
    tampon = bytearray()

    envoyer_ligne(conn, "=== QUIZ QCM RESEAUX & TELECOMS (10 QUESTIONS) ===")
    envoyer_ligne(conn, "Entrez votre pseudo :")

    pseudo = recevoir_ligne(conn, tampon)
    if pseudo is None:
        print(f"Client {addr} déconnecté avant d'indiquer son pseudo.")
        return
    pseudo = pseudo if pseudo else "Anonyme"

    questions_tirage = tirer_questions(pool_questions, NB_QUESTIONS)
    score = 0

    for numero, q in enumerate(questions_tirage, start=1):
        opts = q["options"]
        bonne = str(q["answer"]).upper()

        bloc_question = (
            f"\nQuestion {numero}/{NB_QUESTIONS} : {q['question']}\n"
            f"  A) {opts['A']}\n"
            f"  B) {opts['B']}\n"
            f"  C) {opts['C']}\n"
            f"  D) {opts['D']}\n"
            f"Votre réponse (A, B, C ou D) :"
        )
        envoyer_ligne(conn, bloc_question)

        while True:
            reponse = recevoir_ligne(conn, tampon)
            if reponse is None:
                print(f"Client {addr} ({pseudo}) déconnecté à la question {numero}.")
                return
            reponse_clean = reponse.strip().upper()
            if reponse_clean in REPONSES_VALIDES:
                break
            envoyer_ligne(conn, "Réponse invalide. Saisissez uniquement A, B, C ou D :")

        if verifier_reponse(q, reponse_clean):
            score += 1
            envoyer_ligne(conn, "-> Bonne réponse !")
        else:
            envoyer_ligne(
                conn,
                f"-> Mauvaise réponse. La bonne réponse était {bonne} ({opts[bonne]}).",
            )

    sauvegarder_score(pseudo, score, NB_QUESTIONS, client_ip, SCORES_FILE)
    print(f"Score enregistré pour '{pseudo}' ({client_ip}) : {score}/{NB_QUESTIONS}")

    envoyer_ligne(
        conn,
        (
            f"\n=== FIN DU QUIZ ===\n"
            f"Joueur : {pseudo}\n"
            f"Score final : {score}/{NB_QUESTIONS}\n"
            f"Score sauvegardé dans '{SCORES_FILE}'."
        ),
    )


# --- 4. Boucle principale du serveur mono-client (sans thread) ---


def lancer_serveur() -> None:
    """Démarre le serveur TCP et traite les clients un par un."""
    pool_questions = charger_questions(QUESTIONS_FILE)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as serveur_sock:
        serveur_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        serveur_sock.bind((HOST, PORT))
        serveur_sock.listen(1)
        print(f"Serveur QCM R&T en écoute sur {HOST}:{PORT} (mono-client, sans thread)...")

        while True:
            conn, addr = serveur_sock.accept()
            print(f"Connexion acceptée depuis {addr[0]}:{addr[1]}")
            with conn:
                try:
                    gerer_client(conn, addr, pool_questions)
                except (ConnectionResetError, BrokenPipeError, OSError) as exc:
                    print(f"Erreur réseau avec {addr} : {exc}")
            print(f"Connexion fermée avec {addr[0]}:{addr[1]}. Attente du prochain client...")


if __name__ == "__main__":
    lancer_serveur()