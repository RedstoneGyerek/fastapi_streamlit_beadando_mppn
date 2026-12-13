# Ügyfélkezelő alkalmazás

Többkomponensű Python-projekt Flask REST API-val, Streamlit felülettel és
SQLAlchemy-adatbázisréteggel. A projektben a Flask a feladatkiírás FastAPI-
követelményétől eltérő, a felhasználó által jóváhagyott választás.

## Funkciók és adatút

- Ügyfelek szűrése, lekérése, felvétele, módosítása és törlése.
- Regisztráció és munkamenet-alapú bejelentkezés.
- A Streamlit felület az API-t hívja; a böngészőfelület nem kapcsolódik
  közvetlenül az adatbázishoz. A felület táblázatot, szűrést és diagramokat ad.
- A `GET /ugyfelek/duplikatumok` végpont az azonos email-című ügyfeleket
  csoportosítja. A szabály a kezdő/záró szóközök elhagyása és a kis-/nagybetűk
  egységesítése után legalább két különböző ügyfél-azonosítóval rendelkező
  csoportokat adja vissza. A szabály tiszta függvénye a
  `feldolgozas.find_duplicate_emails`; a Streamlit főoldal az eredményt megjeleníti.
- A `backend_flask.py` SQLAlchemy ORM-modelljei a tartós ügyfél- és felhasználói
  adatokat tárolják. A fájlban lévő négy induló mintaügyfél csak üres adatbázis
  esetén kerül betöltésre.
- Az `automatizalas.py` APSchedulerrel, aszinkron `httpx` kérésekkel ütemezetten
  lekéri az API ügyféladatait, és atomikusan frissíti a JSON-pillanatképet.

Az alkalmazás adatútja: Streamlit szűrő vagy űrlap → `frontend_common.py`
HTTP-kliens → Flask-végpont → SQLAlchemy-munkamenet és
`feldolgozas.find_duplicate_emails` → JSON-válasz → táblázat/diagram.

## Paradigmák és döntések

- **Funkcionális:** a `find_duplicate_emails` azonos bemenetből azonos, rendezett
  eredményt ad, és nem módosít bemenetet vagy végez I/O-t.
- **Objektumorientált:** a `backend_flask.py` SQLAlchemy `Ugyfel` és `Felhasznalo`
  modelljei az adattárolást írják le; az érdemi döntési szabály a külön tiszta
  függvényben van.
- **Procedurális:** az `automatizalas.collect_data`, `save_snapshot` és `refresh`
  külön lépésekre bontják az API-lekérést, validálást és atomikus fájlfrissítést.

Tervezési döntések:

1. Az email-egyezés normalizált összehasonlítást használ, nem automatikus törlést
   vagy rekord-összevonást. Így a rendszer csak felülvizsgálandó találatot jelez,
   és a meglévő adatokat nem módosítja.
2. A backend adatbázis-inicializálása az első kérésig halasztott. Így egy teszt
   importálhatja az alkalmazásgyárat anélkül, hogy a telepített adatbázisba írjon.
3. Az adatfrissítés ideiglenes fájlba ír, majd atomi átnevezéssel cseréli a
   pillanatképet; hibás kérés vagy félbemaradt írás nem írja felül a korábbi fájlt.

## Követelmények, telepítés és indítás

Támogatott helyi környezet: Python 3.12.5 (lásd `.python-version`). Windows alatt,
a projekt gyökeréből:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python start.py
```

A `.env` értékeit szükség szerint módosítsd. A backend önálló indítása:
`python backend_flask.py`; a Streamlit: `streamlit run frontend.py`; a pillanatkép
egyszeri frissítése: `python automatizalas.py`. Ütemezett frissítéshez:
`python automatizalas.py --schedule --interval 3600`. A teljes rendszer
`start.py`-jal indul; a terminálban `Ctrl+C` állítja le a komponenseket.

Fő beállítások:

| Változó | Alapérték | Jelentés |
|---|---|---|
| `DATABASE_URL` | `sqlite+pysqlite:///ugyfelek.db` | SQLAlchemy-kapcsolat |
| `API_URL` | `http://127.0.0.1:8001` | Backend címe, a Streamlit és a karbantartó használja |
| `SESSION_SECRET_KEY` | helyben véletlen kulcs | Flask session aláírókulcs; telepítéskor stabil, titkos értéket állíts be |
| `SESSION_COOKIE_SECURE` | `false` | HTTPS-es telepítésnél `true` legyen |
| `MAINTENANCE_INTERVAL_SECONDS` | `3600` | Pillanatkép-frissítés gyakorisága másodpercben |

A függőségek pontos verzióit a `requirements.txt` rögzíti. PostgreSQL URL esetén
a `psycopg` illesztőprogramot a függőségek telepítik. A valódi `.env` és a
Streamlit-titkok nem kerülhetnek Gitbe.

Render WSGI start parancs: `waitress-serve --listen=0.0.0.0:$PORT backend_flask:app`;
a szolgáltatásban `DATABASE_URL`, `SESSION_SECRET_KEY` és
`SESSION_COOKIE_SECURE=true` titkos beállításként szükséges. A Streamlit Cloud
indítófájlja `frontend.py`, az `API_URL` pedig a backend publikus HTTPS-címe.
Ezek a beállítások a telepítés előkészítését írják le, nem igazolják a jelenlegi
felhős telepítést.

## API

- `GET /` – API-állapot és HATEOAS-hivatkozások.
- `GET /health` – backend és adatbázis-kapcsolat ellenőrzése.
- `GET /ugyfelek?keresztnev=&szul=&limit=` – ügyféllista szűréssel.
- `GET /ugyfelek/{id}` – ügyfél lekérése.
- `GET /ugyfelek/duplikatumok` – normalizált email-egyezések.
- `POST /users`, `POST /sessions`, `GET /sessions/current`,
  `DELETE /sessions/current` – fiók és munkamenet.
- `POST /ugyfelek`, `PUT /ugyfelek/{id}`, `DELETE /ugyfelek/{id}` – bejelentkezést
  igénylő adatváltoztatások.
- `GET /docs` – OpenAPI/Swagger dokumentáció.

A JSON adatbevitelt Pydantic-modellek ellenőrzik. Az ORM-tranzakciók a
SQLAlchemy-munkamenet kontextusában zárulnak; adatbázishibákról a backend
naplózást készít és `503` státusszal válaszol. A kliens időkorlátot használ és
értelmezhető hibaüzenetet jelenít meg.

## Teszt és CI

```powershell
python -m pytest -q
```

A `tests/` csomag rögzített, helyi tesztadatokat használ. Az integrációs teszt
ideiglenes SQLite-adatbázison futtatja a Flask-kérést, valódi ORM-műveletet és
visszaolvasást; nincs szüksége telepített adatbázisra vagy külső szolgáltatásra.
Az automatizálási teszt HTTPX-válaszokat helyettesít, és lefedi az átmeneti
szolgáltatói hibát, a hibás/hiányzó pillanatképet, illetve a félbemaradt ideiglenes
fájl utáni újraírást. A `.github/workflows/tests.yml` push és pull request esetén
ugyanezt a tesztparancsot futtatja.

## Karbantartás és jelenlegi korlátok

Az automatizálás jelenleg **API-adatpillanatképet** készít a `snapshot.json`
fájlba. Ez nem teljes adatbázismentés, nem állít vissza adatbázist, nem hoz létre
felhős adatbázispéldányt, és nem állítja át a backend konfigurációját. Ezért a PDF
6. szakaszában előírt szolgáltatói adatbáziscsere és teljes cserepróba még nincs
megvalósítva. A pillanatképet ne használd adatbázis-helyreállítás egyetlen
mentéseként.

A lokális alapbeállítás SQLite. A Render/Streamlit telepített URL-jei, a
szolgáltatói adatbázis-azonosító, kvóta/jogosultság-ellenőrzés és titokkezelés
nincsenek beállítva ebben a tárolóban; az alkalmazás felhős telepítése és
adatmegőrzési próbája ezért külön üzemeltetési munka. Ne adj meg éles kulcsot
Gitben vagy tesztben. A CI dokumentált sikeres tesztfutást ad, de az előírt
szándékosan hibás majd javított CI-futás linkjeit nem pótolja.

## Források és AI-használat

Az adatbázis induló rekordjai a forráskódban rögzített demonstrációs minták; a
tesztek külön, fiktív adatokat használnak. A módosítások elkészítéséhez
Copilot-alapú AI-asszisztens segített a kód, tesztek és dokumentáció kialakításában.
Az ellenőrzés módja a tesztcsomag futtatása és a változtatások kézi áttekintése;
a bemutatás előtt a hallgatónak a kód működését és korlátait önállóan is meg kell
értenie.
