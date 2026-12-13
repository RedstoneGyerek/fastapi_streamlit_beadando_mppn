# Ügyfélkezelő alkalmazás

Többkomponensű Python-projekt Flask REST API-val, Streamlit felülettel és SQLAlchemy-adatbázisréteggel.

## Funkciók és adatút

- Ügyfelek szűrése, lekérése, felvétele, módosítása és törlése.
- Regisztráció és munkamenet-alapú bejelentkezés.
- A Streamlit felület az API-t hívja; a böngészőfelület nem kapcsolódik közvetlenül az adatbázishoz. A felület táblázatot, szűrést és diagramokat ad.
- A `GET /ugyfelek/duplikatumok` végpont az azonos email-című ügyfeleket csoportosítja.
- A `backend_flask.py` SQLAlchemy ORM-modelljei a tartós ügyfél- és felhasználói adatokat tárolják. A fájlban lévő négy induló mintaügyfél csak üres adatbázis esetén kerül betöltésre.
- Az `automatizalas.py` APSchedulerrel, aszinkron `httpx` kérésekkel ütemezetten lekéri az API ügyféladatait, és atomikusan frissíti a JSON-pillanatképet. A frissítés alatt a backend írási zárat tart fenn; az adatbázist módosító API-kérések a mentés végéig várakoznak.

Az alkalmazás adatútja: Streamlit szűrő vagy űrlap → `frontend_common.py` HTTP-kliens → Flask-végpont → SQLAlchemy-munkamenet és `feldolgozas.find_duplicate_emails` → JSON-válasz → táblázat/diagram.

## Paradigmák és döntések

- **Funkcionális:** a `find_duplicate_emails` azonos bemenetből azonos, rendezett eredményt ad, és nem módosít bemenetet vagy végez I/O műveletet.
- **Objektumorientált:** a `backend_flask.py` SQLAlchemy `Ugyfel` és `Felhasznalo` modelljei az adattárolást írják le; az érdemi döntési szabály a külön tiszta függvényben van.
- **Procedurális:** az `automatizalas.collect_data`, `save_snapshot` és `refresh` külön lépésekre bontják az API-lekérést, validálást és fájlfrissítést.

Tervezési döntések:

1. Az email-egyezés normalizált összehasonlítást használ, nem automatikus törlést vagy rekord-összevonást. Így a rendszer csak felülvizsgálandó találatot jelez, és a meglévő adatokat nem módosítja.
2. A backend adatbázis-inicializálása az első kérésig halasztott. Így egy teszt importálhatja az alkalmazásgyárat anélkül, hogy a telepített adatbázisba írna.
3. Az adatfrissítés ideiglenes fájlba ír, majd atomi műveletekkel cseréli a pillanatképet. Hibás kérés vagy megszakított írás nem írja felül a korábbi fájlt.

## Követelmények, telepítés és indítás

Támogatott helyi környezet: Python 3.12.5 (lásd `.python-version`). Windows alatt, a projekt gyökeréből:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python start.py
```

A backend önálló indítása: `python backend_flask.py`;
Streamlit frontend önálló indítása: `streamlit run frontend.py`
Pillanatkép egyszeri frissítése: `python automatizalas.py` (külön indításkor állítsd be a `SNAPSHOT_CONTROL_TOKEN` értékét a backenddel azonosra).
Ütemezett frissítéshez: `python automatizalas.py --schedule --interval 3600` (ugyanazzal a vezérlőkulccsal).
A teljes rendszer `start.py`-jal indul, `Ctrl+C` állítja le a komponenseket.

Fő beállítások (`.env`):

| Változó | Alapérték | Jelentés |
|---|---|---|
| `DATABASE_URL` | `sqlite+pysqlite:///ugyfelek.db` | SQLAlchemy-kapcsolat |
| `API_URL` | `http://127.0.0.1:8001` | Backend címe, a Streamlit és a karbantartó használja |
| `SESSION_SECRET_KEY` | helyben véletlen kulcs | Flask session aláírókulcs; telepítéskor stabil, titkos értéket állíts be |
| `SESSION_COOKIE_SECURE` | `false` | HTTPS-es telepítésnél `true` legyen |
| `SNAPSHOT_CONTROL_TOKEN` | a `start.py` induláskor véletlenül generálja | A snapshot-folyamat és a backend közötti vezérlőkulcs; külön indításnál mindkét folyamatnak ugyanazt az értéket kell megadni |
| `MAINTENANCE_INTERVAL_SECONDS` | `3600` | Pillanatkép-frissítés gyakorisága másodpercben |

A függőségek pontos verzióit a `requirements.txt` rögzíti. PostgreSQL URL esetén a `psycopg` illesztőprogramot a függőségek telepítik. A valódi `.env` és a Streamlit-titkok Git-ignorálva vannak.

Render WSGI start parancs: `waitress-serve --listen=0.0.0.0:$PORT backend_flask:app`; a szolgáltatásban `DATABASE_URL`, `SESSION_SECRET_KEY` és `SESSION_COOKIE_SECURE=true` titkos beállításként szükséges. A Streamlit Cloud indítófájlja `frontend.py`, az `API_URL` pedig a backend publikus HTTPS-címe. Ezek a beállítások a telepítés előkészítését írják le, nem igazolják a jelenlegi felhős telepítést.

## API

- `GET /`: API-állapot és HATEOAS-hivatkozások
- `GET /health`: backend és adatbázis-kapcsolat ellenőrzése
- `GET /ugyfelek?keresztnev=&szul=&limit=` – ügyféllista szűréssel
- `GET /ugyfelek/{id}`: ügyfél lekérése
- `GET /ugyfelek/duplikatumok`: normalizált email-egyezések
- `POST /users`, `POST /sessions`, `GET /sessions/current`, `DELETE /sessions/current`: fiók és munkamenet műveletei
- `POST /ugyfelek`, `PUT /ugyfelek/{id}`, `DELETE /ugyfelek/{id}`: bejelentkezést igénylő adatváltoztatások
- `GET /docs`: OpenAPI/Swagger dokumentáció

A JSON adatbevitelt Pydantic-modellek ellenőrzik. Az ORM-tranzakciók a SQLAlchemy-munkamenet kontextusában zárulnak; adatbázishibákról a backend naplózást készít és szükség esetén `503` státusszal válaszol. A snapshot-folyamat a védett karbantartási végponton zárat kér, amit mentés után mindig felold; a zár legfeljebb öt percig él, így egy megszakadt frissítés sem blokkolhatja korlátlan ideig az írásokat. A kliens időkorlátot használ és értelmezhető hibaüzenetet jelenít meg.

## Teszt és CI

```powershell
python -m pytest -q
```

A `tests/` csomag rögzített, helyi tesztadatokat használ. Az integrációs teszt ideiglenes SQLite-adatbázison futtatja a Flask-kérést, valódi ORM-műveletet és visszaolvasást; ellenőrzi azt is, hogy az írási zár a snapshot alatt megállítja az adatbázis-módosítást. Nincs szüksége telepített adatbázisra vagy külső szolgáltatásra.
Az automatizálási teszt HTTPX-válaszokat helyettesít, és lefedi az átmeneti szolgáltatói hibát, a hibás/hiányzó pillanatképet, illetve a félbemaradt ideiglenes fájl utáni újraírást. A `.github/workflows/tests.yml` push és pull request esetén ugyanezt a tesztparancsot futtatja.


ait használtam egyes részekben :}
