"""Question bank sources. Math questions are COMPUTED (answer is derived, never typed by hand).
Static questions are well-known facts; the seeder re-validates structure before writing."""
from __future__ import annotations

import hashlib
import random

# (kind, difficulty, question, correct, [3 wrong])
STATIC = [
    # ---- general / easy
    ("general", "easy", "What is the capital of Japan?", "Tokyo", ["Kyoto", "Osaka", "Nagoya"]),
    ("general", "easy", "How many continents are there?", "7", ["5", "6", "8"]),
    ("general", "easy", "Which is the largest planet in our solar system?", "Jupiter", ["Saturn", "Neptune", "Earth"]),
    ("general", "easy", "H2O is the chemical formula for what?", "Water", ["Hydrogen", "Oxygen", "Salt"]),
    ("general", "easy", "Which is the fastest land animal?", "Cheetah", ["Lion", "Horse", "Leopard"]),
    ("general", "easy", "Which is the largest ocean on Earth?", "Pacific Ocean", ["Atlantic Ocean", "Indian Ocean", "Arctic Ocean"]),
    ("general", "easy", "What is the national animal of India?", "Tiger", ["Lion", "Elephant", "Leopard"]),
    ("general", "easy", "How many days are there in a leap year?", "366", ["365", "364", "367"]),
    ("general", "easy", "Which gas do plants absorb from the air for photosynthesis?", "Carbon dioxide", ["Oxygen", "Nitrogen", "Hydrogen"]),
    ("general", "easy", "Which planet is known as the Red Planet?", "Mars", ["Venus", "Mercury", "Jupiter"]),
    ("general", "easy", "What is the capital of France?", "Paris", ["Lyon", "Marseille", "Nice"]),
    ("general", "easy", "Who wrote Romeo and Juliet?", "William Shakespeare", ["Charles Dickens", "Mark Twain", "Jane Austen"]),
    ("general", "easy", "How many sides does a hexagon have?", "6", ["5", "7", "8"]),
    ("general", "easy", "Which is the national bird of India?", "Peacock", ["Sparrow", "Parrot", "Eagle"]),
    ("general", "easy", "The Taj Mahal is located in which Indian city?", "Agra", ["Delhi", "Jaipur", "Lucknow"]),
    ("general", "easy", "Which organ pumps blood through the human body?", "Heart", ["Liver", "Lungs", "Kidney"]),
    ("general", "easy", "Which city is called the Pink City of India?", "Jaipur", ["Jodhpur", "Udaipur", "Agra"]),
    ("general", "easy", "Which is the largest mammal?", "Blue whale", ["Elephant", "Giraffe", "Hippopotamus"]),
    ("general", "easy", "What is the powerhouse of the cell?", "Mitochondria", ["Nucleus", "Ribosome", "Golgi body"]),
    # ---- general / medium
    ("general", "medium", "What is the capital of Australia?", "Canberra", ["Sydney", "Melbourne", "Perth"]),
    ("general", "medium", "What is the chemical symbol for gold?", "Au", ["Ag", "Gd", "Go"]),
    ("general", "medium", "Who painted the Mona Lisa?", "Leonardo da Vinci", ["Michelangelo", "Raphael", "Vincent van Gogh"]),
    ("general", "medium", "What is the hardest natural substance on Earth?", "Diamond", ["Quartz", "Iron", "Granite"]),
    ("general", "medium", "Which planet is famous for its prominent rings?", "Saturn", ["Mars", "Mercury", "Venus"]),
    ("general", "medium", "How many bones does an adult human body have?", "206", ["201", "212", "300"]),
    ("general", "medium", "What is the currency of Japan?", "Yen", ["Won", "Yuan", "Ringgit"]),
    ("general", "medium", "Who developed the theory of general relativity?", "Albert Einstein", ["Isaac Newton", "Niels Bohr", "Galileo Galilei"]),
    ("general", "medium", "What is the capital of Odisha?", "Bhubaneswar", ["Cuttack", "Puri", "Rourkela"]),
    ("general", "medium", "What is the chemical symbol of sodium?", "Na", ["So", "S", "Sd"]),
    ("general", "medium", "In which year did India gain independence?", "1947", ["1942", "1950", "1935"]),
    ("general", "medium", "Who was the first human to walk on the Moon?", "Neil Armstrong", ["Buzz Aldrin", "Yuri Gagarin", "Michael Collins"]),
    ("general", "medium", "Which metal is liquid at room temperature?", "Mercury", ["Iron", "Lead", "Zinc"]),
    ("general", "medium", "Who discovered penicillin?", "Alexander Fleming", ["Louis Pasteur", "Marie Curie", "Robert Koch"]),
    ("general", "medium", "Who was the first Indian to win a Nobel Prize?", "Rabindranath Tagore", ["C. V. Raman", "Amartya Sen", "Mother Teresa"]),
    ("general", "medium", "Approximately how fast does light travel in a vacuum?", "300,000 km/s", ["30,000 km/s", "3,000 km/s", "3,000,000 km/s"]),
    # ---- general / hard
    ("general", "hard", "Which element has the atomic number 79?", "Gold", ["Silver", "Platinum", "Copper"]),
    ("general", "hard", "What is the largest desert in the world by area?", "Antarctic Desert", ["Sahara Desert", "Gobi Desert", "Arabian Desert"]),
    ("general", "hard", "Who wrote 'The Republic'?", "Plato", ["Aristotle", "Socrates", "Homer"]),
    ("general", "hard", "What is the capital of Canada?", "Ottawa", ["Toronto", "Vancouver", "Montreal"]),
    ("general", "hard", "In which year did World War II end?", "1945", ["1944", "1946", "1939"]),
    ("general", "hard", "Which planet in our solar system has the shortest day?", "Jupiter", ["Earth", "Mars", "Venus"]),
    ("general", "hard", "The Battle of Plassey was fought in which year?", "1757", ["1764", "1857", "1707"]),
    ("general", "hard", "What is the smallest country in the world by area?", "Vatican City", ["Monaco", "San Marino", "Liechtenstein"]),
    ("general", "hard", "How many chromosomes does a normal human cell have?", "46", ["44", "48", "23"]),
    # ---- anime
    ("anime", "easy", "Who is the main protagonist of Naruto?", "Naruto Uzumaki", ["Sasuke Uchiha", "Kakashi Hatake", "Sakura Haruno"]),
    ("anime", "easy", "Who is the captain of the Straw Hat Pirates?", "Monkey D. Luffy", ["Roronoa Zoro", "Sanji", "Usopp"]),
    ("anime", "easy", "What race is Goku from Dragon Ball?", "Saiyan", ["Namekian", "Human", "Frieza Race"]),
    ("anime", "easy", "Which Pokémon is Ash's best-known partner?", "Pikachu", ["Charmander", "Bulbasaur", "Squirtle"]),
    ("anime", "easy", "Who is the main protagonist of Demon Slayer?", "Tanjiro Kamado", ["Zenitsu Agatsuma", "Inosuke Hashibira", "Giyu Tomioka"]),
    ("anime", "medium", "Who wrote the manga One Piece?", "Eiichiro Oda", ["Masashi Kishimoto", "Akira Toriyama", "Tite Kubo"]),
    ("anime", "medium", "Which studio produced Spirited Away?", "Studio Ghibli", ["Madhouse", "Bones", "Kyoto Animation"]),
    ("anime", "medium", "Which shinigami drops the Death Note into the human world?", "Ryuk", ["Rem", "Sidoh", "Gelus"]),
    ("anime", "medium", "Who is the main protagonist of Attack on Titan?", "Eren Yeager", ["Levi Ackerman", "Armin Arlert", "Jean Kirstein"]),
    ("anime", "medium", "Who is the main protagonist of Jujutsu Kaisen?", "Yuji Itadori", ["Megumi Fushiguro", "Satoru Gojo", "Nobara Kugisaki"]),
    ("anime", "medium", "Who is the main protagonist of My Hero Academia?", "Izuku Midoriya", ["Katsuki Bakugo", "Shoto Todoroki", "Tenya Iida"]),
    ("anime", "medium", "Who created Dragon Ball?", "Akira Toriyama", ["Eiichiro Oda", "Hirohiko Araki", "Yoshihiro Togashi"]),
    ("anime", "medium", "Which anime features the Survey Corps?", "Attack on Titan", ["Naruto", "Bleach", "Fairy Tail"]),
    ("anime", "hard", "Which studio animated the Demon Slayer TV anime?", "ufotable", ["MAPPA", "Wit Studio", "Trigger"]),
    ("anime", "hard", "What are the names of the brothers in Fullmetal Alchemist?", "Edward and Alphonse Elric", ["Edward and Roy Elric", "Alphonse and Van Hohenheim", "Ed and Winry Elric"]),
    ("anime", "hard", "What is Anya Forger's special ability in Spy x Family?", "Telepathy", ["Invisibility", "Super strength", "Time travel"]),
    ("anime", "hard", "What is Roronoa Zoro's fighting style called?", "Three-Sword Style", ["Water Breathing", "Dual Blade Style", "Iaido Style"]),
    ("anime", "hard", "What is Light Yagami's alias in Death Note?", "Kira", ["L", "Near", "Mello"]),
    ("anime", "hard", "What is the real name of Sailor Moon?", "Usagi Tsukino", ["Ami Mizuno", "Rei Hino", "Makoto Kino"]),
]


def _opts(correct: int, spread: int, rng: random.Random) -> list[int]:
    wrong: set[int] = set()
    while len(wrong) < 3:
        d = rng.choice([-1, 1]) * rng.randint(1, max(2, spread))
        v = correct + d
        if v > 0 and v != correct:
            wrong.add(v)
    return list(wrong)


def generate_math(seed: int = 7) -> list[tuple]:
    """Computed arithmetic questions (Hinglish phrasing, like the DIMAAG KI GHANTI example)."""
    rng = random.Random(seed)
    out = []
    for n in range(2, 10):
        out.append(("math", "easy", f"{n} ka cube kitna hai?", n ** 3, _opts(n ** 3, 20, rng)))
    for n in range(10, 21):
        out.append(("math", "medium", f"{n} ka cube kitna hai?", n ** 3, _opts(n ** 3, 60, rng)))
    for n in range(21, 36):
        out.append(("math", "hard", f"{n} ka cube kitna hai?", n ** 3, _opts(n ** 3, 200, rng)))
    for n in range(11, 21):
        out.append(("math", "easy", f"{n} ka square kitna hai?", n * n, _opts(n * n, 15, rng)))
    for n in range(21, 51):
        out.append(("math", "medium", f"{n} ka square kitna hai?", n * n, _opts(n * n, 40, rng)))
    for n in range(51, 100):
        out.append(("math", "hard", f"{n} ka square kitna hai?", n * n, _opts(n * n, 90, rng)))
    for _ in range(40):
        a, b = rng.randint(3, 12), rng.randint(3, 12)
        out.append(("math", "easy", f"{a} × {b} = ?", a * b, _opts(a * b, 8, rng)))
    for _ in range(40):
        a, b = rng.randint(12, 30), rng.randint(11, 25)
        out.append(("math", "medium", f"{a} × {b} = ?", a * b, _opts(a * b, 25, rng)))
    for _ in range(40):
        a, b = rng.randint(101, 399), rng.randint(12, 49)
        out.append(("math", "hard", f"{a} × {b} = ?", a * b, _opts(a * b, 120, rng)))
    for n in range(10, 41, 2):
        out.append(("math", "medium", f"1 se {n} tak ke numbers ka sum kitna hai?", n * (n + 1) // 2, _opts(n * (n + 1) // 2, 25, rng)))
    for p in (10, 20, 25, 50, 5):
        for x in (80, 120, 200, 360, 440, 640):
            ans = p * x // 100
            if p * x % 100 == 0:
                out.append(("math", "easy", f"{x} ka {p}% kitna hota hai?", ans, _opts(ans, 12, rng)))
    return out


def build_all(seed: int = 7) -> list[dict]:
    """Return validated question docs (id, kind, difficulty, question, options, answer)."""
    rng = random.Random(seed)
    docs, seen = [], set()
    for kind, diff, q, correct, wrong in list(STATIC) + generate_math(seed):
        correct, wrong = str(correct), [str(w) for w in wrong]
        options = [correct] + wrong
        if len(set(options)) != 4:
            raise ValueError(f"duplicate options in: {q}")
        rng.shuffle(options)
        qid = hashlib.sha1(f"{kind}|{q}".encode()).hexdigest()[:20]
        if qid in seen:
            continue
        seen.add(qid)
        docs.append({"id": qid, "kind": kind, "difficulty": diff, "question": q,
                     "options": options, "answer_index": options.index(correct), "verified": True})
    return docs
