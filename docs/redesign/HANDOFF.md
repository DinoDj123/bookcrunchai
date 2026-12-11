# bookcrunch.ai — redizajn interfejsa (predaja dizajna)

Ovaj dokument opisuje novi izgled frontenda. Referentni ekrani su u `screens/desktop/` (1440 px) i
`screens/phone/` (390 px), kao HTML i PNG. HTML fajlovi su samo referenca za izgled: ne kopiraj ih
u kod, nego isti izgled napravi postojećim komponentama (Tailwind + shadcn/ui).

Na PNG snimcima je zamjenski serif font jer su pravljeni bez interneta; u HTML fajlovima i u
aplikaciji naslovi i tekst za čitanje koriste Source Serif 4.

Izvor dizajna: platno „BookCrunch redizajn – 3 stila“, stranica „Finalni dizajn“.

## 0. Pravila koja se ne krše

1. **Animacije se ne mijenjaju.** `components/book/ReadingAnimation.tsx`,
   `components/summary/CrunchAnimation.tsx` i keyframe-ovi u `app/globals.css` (`read-*`,
   `crunch-*`, `indeterminate`) ostaju tačno kakvi su na grani `feat/book-loading-animation`.
   Mijenja se samo ono što je oko njih (kartica, naslov, razmaci).
2. **Pristupačni nazivi koje koriste e2e testovi ostaju isti** (`frontend/e2e/*.spec.ts`):
   naslovi „Log in“, „My books“, „Overview“, „Chapter by chapter“; dugmad „Log in“, „Log out“,
   „Create account“, „Generate summary“, „Ask“, „Try again“; tabovi „Summary“, „Contents“, „Cost“,
   „Ask“; link „← Library“; linkovi koji sadrže „Back to the answer“ i „Back to the book“;
   `complementary` sa imenom „Key ideas“; lista „Citations“; linkovi „Citation 1: …“; labela
   „Ask a question about this book“; tekstovi „Ready“, „Cited passage“,
   „You have not uploaded a book yet.“, „The earlier questions could not be loaded“, „N chapters“.
   Ako dizajn prikazuje drugačiji vidljivi tekst, zadrži ovaj naziv (vidljivo ili kao
   `aria-label`). e2e testove ne mijenjaj da bi prošli.
3. **Boje ostaju iz specifikacije 8.3** (već su u `globals.css`). Sitan sporedni tekst je
   `--muted-foreground` (#626C84); `--subtle` (#8A93A8) samo za velik tekst i ikonice.
4. **Odstupanje od specifikacije 8.3:** uvodi se serif font (Source Serif 4) za naslove i tekst za
   čitanje. Interfejs (dugmad, tabovi, labele, meta podaci) ostaje sistemski sans-serif.
   `docs/specification.md` ne mijenjaj u ovom zadatku: tekst za 8.3 dopisuje Daris nakon dogovora
   sa mentorima. Odstupanje navedi u opisu pull requesta.
5. Radi od 360 px do desktopa; raspored se mijenja na 640 px (`sm:`) i 1024 px (`lg:`).
   WCAG 2.1 AA: kontrast, tastatura, vidljiv fokus, labele na svim poljima.

## 1. Zajedničko

### Font
- `next/font/google`, `Source_Serif_4`, težine 400 i 600, italic 400, `display: "swap"`,
  CSS promjenljiva npr. `--font-serif`; u `@theme inline` dodaj `--font-serif`, pa se koristi
  klasom `font-serif`.
- Serif ide na: naslove stranica (h1), nazive knjiga, naslove sekcija („My books“, „Demo library“,
  „Overview“, „Chapter by chapter“, „Key ideas“, „Have a question?“, „Sources“,
  „Processing the book“, „Generating the summary“), tekst sažetka, tekst odgovora, tekst poglavlja
  u čitaču i citate (italic).
- Tekst za čitanje: 18 px, prored 1,6, najviše oko 70 znakova u redu (`reading-text` uz 18 px).

### Boje koje se dodaju (nijanse postojećih)
| Namjena | Boja | Predlog tokena |
|---|---|---|
| Svijetla nijansa akcenta (ikonice, avatar, korice) | `#E3EAFA` | `--accent-soft` |
| Izabrani jezik, prevlačenje fajla preko zone | `#EEF2FD` | `--accent-softer` |
| Pozadina statusa „Ready“ | `#EAF5EF` | `--success-soft` |
| Pozadina statusa „Processing“ | `#FBF3E6` | `--warning-soft` |
| Pozadina statusa „Failed“ / greške | `#FDF2F1` | `--error-soft` |
| Obrub korica knjige koja nije obrađena | `#E8B4AE` | — |

Zelena i narandžasta iz palete (#2E8B57, #B7791F) nemaju dovoljan kontrast za sitan tekst na
bijeloj, pa su samo tačkice; tekst statusa je tamni (`--foreground`). „Failed“ može biti crven
(#C0392B) jer on prolazi AA.

### Logo
Ikonica otvorene knjige (linija, akcentna boja) + `bookcrunch` (serif, 600) + `.ai`
(serif, 400, `--muted-foreground`). SVG ikonice (24×24, stroke 1.6):
```
<path d="M12 6.5C10 5 7 4.5 3.5 5v13c3.5-.5 6.5 0 8.5 1.5 2-1.5 5-2 8.5-1.5V5C17 4.5 14 5 12 6.5z"/>
<path d="M12 6.5v13"/>
```
Napravi komponentu `Logo` i koristi je u zaglavlju i na Login/Register.

### Zaglavlje (sve stranice u `(app)`)
Bijelo, donja linija `--border`, sadržaj najviše 1200 px. Lijevo logo, desno: krug sa inicijalom
korisnika (32 px, `--accent-soft`, akcentni tekst), email (sakriven ispod 640 px), dugme
„Log out“ (outline).

### Pozadina i kartice
Stranice aplikacije imaju pozadinu `--surface` (#F4F6FA); sadržaj je u bijelim karticama
(obrub `--border`, zaobljenje 8 px, vrlo blaga sjenka). Login/Register su bijeli.

### Statusi (`StatusBadge`)
Pilule visine 24–26 px: tačkica u boji statusa + tamni tekst na soft pozadini („Ready“,
„Processing · 60%“, „Failed“).

### Korice knjige (nova komponenta `BookCover`)
- Uspravne 2:3, zaobljenje 6 px, unutrašnji razmak 16/14 px.
- Gore: autor, 10 px, velika slova, razmak slova 0,12em.
- Dolje: naziv knjige, serif 22 px (19 px ispod 640 px), prelama se unutar korica
  (`overflow-wrap: anywhere`, najviše 5 redova sa `line-clamp`). Naziv nikad ne viri iz korica.
- Boja se bira iz naziva/ID-a knjige (uvijek ista za istu knjigu) od četiri varijante:
  tamnoplava `#2B3550` + bijeli tekst; akcentna `#2F5BD3` + bijeli tekst; `--accent-soft` + tamni
  tekst; `--surface` sa obrubom + tamni tekst.
- Knjiga koja se obrađuje: traka napretka 4 px na dnu korica (akcentna, širina = procenat).
- Knjiga koja nije obrađena: bijele korice, obrub `#E8B4AE`, prigušen tekst.
- Mala verzija u kartici knjige (84×126) i u zaglavlju sažetka (72×108).

### Izbor dužine i jezika (`OptionGroup`)
Oba ostaju radio grupe u `fieldset` (jedan klik, strelice na tastaturi rade). Isti okvir za oba:
siva staza (`--surface`, padding 3 px, zaobljenje 8 px), opcije visine 32 px, 14 px, 600.
Natpis („Length“, „Language“, „Answer in“) stoji lijevo od staze, u istom redu.
- **Dužina** (`variant="segmented"`, kao sada): izabrana opcija je bijela, sa blagom sjenkom.
- **Jezik** (`variant="chips"`): izabrana opcija ima pozadinu `#EEF2FD`, akcentni tekst, unutrašnji
  obrub 1 px u akcentnoj boji i kvačicu (lucide `Check`, 14 px) ispred teksta.

## 2. Ekrani

### 2.1 Log in / Register (`(auth)`, `AuthForm`)
- **Desktop:** dvije polovine. Lijevo `--surface`: logo gore, rečenica „Upload a book, read its
  summary in five minutes, and ask it questions. Every answer points to the passage it came
  from.“ (serif 40 px). Desno bijelo: forma kreće od vrha (padding 52/56 px, ne centrira se po
  visini), širina do 440 px.
- Forma: h1 „Log in“ serif 48 px; „Welcome back to your library.“ 17 px; labele 15 px; polja
  54 px, tekst 16 px; dugme „Log in“ 54 px; linija; „No account yet? Create an account“.
- **Oko za šifru:** dugme u polju desno, `aria-label` „Show password“ / „Hide password“,
  `aria-pressed`, mijenja `type` između `password` i `text`.
- **Telefon (ispod 640 px):** cijela stranica bijela. Gore samo logo (padding 16/20 px), bez
  rečenice. Forma odmah ispod (padding 28/20 px), h1 38 px, polja i dugme 52 px.
- Register koristi isti raspored.

### 2.2 Library (`Library`, `UploadDropzone`)
- Gornje dugme „Upload book“ se uklanja; glavni dio stranice je zona za upload.
- **Zona:** bijela, isprekidani obrub 2 px `--input`, zaobljenje 8 px, najmanja visina 380 px,
  sadržaj centriran: krug 64 px (`--accent-soft`) sa ikonicom uploada; naslov
  „Drop a book here“ (serif 34 px); rečenica „Get a summary in five minutes and ask the book
  questions. Every answer shows the passage it came from.“ (16 px); primarno dugme
  „Choose a file“ (44 px, ikonica +); „or drag it anywhere into this box“ (14 px);
  pilule „EPUB“ i „PDF“.
- **Dok se fajl prevlači preko zone:** obrub akcentni, pozadina `#EEF2FD`, krug akcentni sa
  bijelom ikonicom, naslov „Release to upload“.
- Ispod zone: „My books“ (serif 26 px) + pilula „3 books“, mreža korica; zatim linija i
  „Demo library“ + pilula + „Already processed — open one to try the summary and questions“.
- Mreža: 5 kolona od 1024 px, 3 kolone od 640 px, 2 kolone ispod 640 px. Ispod korica: naziv
  (serif 17 px, 600), status pilula, meta („PDF · 114,634 words“).
- **Telefon:** u zoni nema naslova ni rečenice (naslov ostaje samo za čitač ekrana, npr.
  `sr-only` „Upload a book“) i nema „or drag it…“; ostaju ikonica, „Choose a file“, EPUB/PDF.
- Prazna biblioteka: zadrži tekst „You have not uploaded a book yet.“

### 2.3 Stranica knjige (`BookView`) — zajednički dio
- Link „← Library“ gore lijevo (zadržati tačan naziv).
- Bijela kartica knjige: male korice 84×126, h1 naziv (serif 32 px, 24 px ispod 640 px), autor,
  pilule (status, format, broj riječi, „N chapters“), dugme „Delete book“ (outline, crveni tekst,
  ikonica kante; ispod 640 px preko cijele širine).
- Tabovi: podvučeni, ikonice ispred teksta (Summary, Contents, Cost, Ask), aktivni tab ima
  akcentnu liniju 2 px. Ispod 640 px bez ikonica i sa horizontalnim skrolom ako ne stanu.

### 2.4 Obrada (`ProcessingStatus`)
- Bijela kartica: naslov „Processing the book“ (serif 21 px); ispod siva ploča (`--surface`,
  zaobljenje 8 px) u kojoj je `ReadingAnimation` **bez izmjena**; red sa fazom („Chapter notes“,
  600) i procentom (desno); `Progress` visine 8 px na sivoj stazi; „The summary, contents and
  questions open when processing is done.“ (14 px, prigušeno).
- Završeno: ista kartica, animacija sa `done`, „Book processed“ i 100%,
  „Every chapter has its notes. You can now generate a summary and ask questions.“
- Dok traje obrada: tabovi osim Summary su onemogućeni, ispod je skeleton i rečenica
  „A summary can be generated once the book has been processed.“

### 2.5 Sažetak (`SummaryTab`, `SummaryView`)
- Bijela kartica. Gore traka: Length (segmented) i Language (chips), desno
  „1,104 words · about 5 min“ sa ikonicom sata (ispod 640 px ide u novi red).
- Tijelo: „Overview“ i „Chapter by chapter“ (serif 22 px), tekst serif 18 px; poglavlja sa malim
  brojem u sivom kvadratu i nazivom (serif 18 px, 600).
- Desno (od 1024 px; ispod toga ispod kartice): kartica „Key ideas“ (`complementary`, ime
  „Key ideas“): svaka ideja u sivoj kutiji, serif 15,5 px, link na poglavlje; kartica
  „Have a question?“ sa dugmetom „Ask this book“ (otvara tab Ask).
- Nema sažetka: centrirano „This book has no 5-minute summary in English yet.“ (serif 19 px) i
  dugme „Generate summary“.
- **Sažetak se piše:** traka Length/Language ostaje gore; ispod centrirana kartica:
  „Generating the summary“ (serif 21 px), siva ploča sa `CrunchAnimation` **bez izmjena**,
  „Writing the summary“, neodređena traka (`animate-indeterminate`, bez procenta) i „This can take
  a few minutes. You can leave this page. The summary is saved when it is finished.“
  Na platnu je ovaj ekran nacrtan sa centriranim naslovom knjige (raspored iz stila C); u kodu
  zaglavlje knjige ostaje isto kao na ostalim tabovima, mijenja se samo sadržaj taba.

### 2.6 Pitanja (`AskTab`, `AnswerView`, `CitationNumber`)
- Svako pitanje je bijela kartica (`article`, ime „Question: …“): krug sa inicijalom, pitanje
  (serif 19 px, 600), odgovor (serif 18 px) sa brojevima citata (akcentni kvadratić, bijeli broj).
  Izabrani odgovor ima akcentni obrub.
- Desno (od 1024 px; ispod toga ispod pitanja) kartica „Sources“ za izabrani odgovor: za svaki
  citat broj + naziv poglavlja (link), citat (serif italic 15,5 px) i „Open in reader →“.
  U odgovoru tekst „shown on the right“ ispod 1024 px postaje „shown below“.
- Knjiga ne odgovara: siva kutija sa ikonicom, „Not answered by the book“ + objašnjenje.
- Odgovor se piše: „Finding the passages and writing the answer…“ (akcentno), neodređena traka,
  skeleton, „This usually takes up to 15 seconds.“
- Forma za pitanje: bijela kartica sa sjenkom; polje (labela „Ask a question about this book“
  mora ostati), Answer in (chips), brojač „0/500“, dugme „Ask“.
- Ispod 640 px odgovor nema uvlačenje od 40 px.

### 2.7 Čitač (`ChapterReader`)
- Gore traka u `--accent-soft`: „1“ + „Opened from a citation in your answer“ i
  „← Back to the answer“. Link „Back to the book“ zadržati.
- Lijevo (od 640 px) kartica sa sadržajem knjige (lista poglavlja, aktivno poglavlje istaknuto);
  ispod 640 px se ne prikazuje.
- Desno bijela kartica: „Chapter 2 of 16“ (akcentno, 13 px), h1 naziv poglavlja (serif 38 px,
  28 px ispod 640 px), tekst serif 18 px. Citirani pasus: siva pozadina, akcentni unutrašnji obrub
  1,5 px, oznaka „1 · Cited passage“ na gornjoj ivici.
- Dolje: prethodno poglavlje (outline) i sljedeće (primarno dugme).

## 3. Stanja bez posebnog dizajna
Neuspjela obrada, neuspio sažetak, greška pri učitavanju pitanja („Try again“), potvrda brisanja,
„Book not found“: uskladi ih sa ovim stilom (bijela kartica, soft pozadina za grešku, tekst greške
#C0392B, serif naslov), bez novih elemenata.

## 4. Provjera
- `npm run lint`, `npm run typecheck`, `npm run build` u `frontend/` bez grešaka.
- e2e testovi prolaze bez izmjena testova.
- Svaki ekran pogledan na 390 px, 768 px i 1440 px i upoređen sa `screens/`.
