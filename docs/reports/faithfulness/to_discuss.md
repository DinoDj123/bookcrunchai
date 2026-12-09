# Faithfulness evaluation: to discuss at the joint session

From `labels.csv` (`python scripts/pipeline_faithfulness.py merge`, both files labelled). `label_final` is empty for the 10 calibration claims and for the disagreements on "both"; write it by hand in `labels.csv` after this session (save as CSV UTF-8), then run `score`.

## Agreement on the 20 "both" claims

- Same label: 18 of 20 (90%).
- Labels: Dino 15 supported, 5 partially, 0 not_supported; Daris 17 supported, 3 partially, 0 not_supported.
- Cohen's kappa: 0.6923 (observed 0.90, by chance 0.6750).
- Kappa is lower than the raw agreement because almost every label is "supported": by chance alone the two would agree on most claims.

## (a) The 10 calibration claims

Labelled by neither file; decide each one together.

1. **meditations-cnr-054**, Meditations (Montenegrin), chapter 12: THE TENTH BOOK  
   Treba djelovati za zajedničko dobro i izbjegavati ponos.  
   label_final: ____
2. **meditations-en-018**, Meditations (English), chapter 4: THE SECOND BOOK  
   Life consists only of the present moment, and the only lasting value is philosophy, which protects the inner spirit and accepts all events as natural.  
   label_final: ____
3. **pride-and-prejudice-cnr-019**, Pride and Prejudice (Montenegrin), chapter 12: CHAPTER X  
   Darcy pokazuje privlačnost prema Elizabeth uprkos njenim vezama.  
   label_final: ____
4. **pride-and-prejudice-cnr-088**, Pride and Prejudice (Montenegrin), chapter 56: CHAPTER LIV  
   Bingley i Darcy ponovo dolaze na večeru.  
   label_final: ____
5. **pride-and-prejudice-en-015**, Pride and Prejudice (English), chapter 9: CHAPTER VII  
   Jane falls ill at Netherfield; Elizabeth walks there to care for her, surprising the guests.  
   label_final: ____
6. **pride-and-prejudice-en-057**, Pride and Prejudice (English), chapter 34: CHAPTER XXXII  
   Charlotte suggests Darcy might be in love with Elizabeth.  
   label_final: ____
7. **the-prince-cnr-004**, The Prince (Montenegrin), overview  
   Vladar mora znati koristiti i snagu i lukavost, a sigurnije je biti strahan nego voljen, pod uslovom da izbjegava mržnju naroda.  
   label_final: ____
8. **the-prince-cnr-028**, The Prince (Montenegrin), chapter 13: CHAPTER X. CONCERNING THE WAY IN WHICH THE STRENGTH OF ALL PRINCIPALITIES OUGHT TO BE MEASURED  
   Snaga kneževina mjeri se sposobnošću vladara da se sam odbrani svojim resursima ili da koristi utvrđene gradove.  
   label_final: ____
9. **the-prince-en-004**, The Prince (English), overview  
   It concludes with an analysis of why Italian states failed and an appeal for a leader to liberate Italy from foreign control using a national army.  
   label_final: ____
10. **the-prince-en-008**, The Prince (English), chapter 2: INTRODUCTION  
   After the Medici returned and he was imprisoned, he retired to San Casciano.  
   label_final: ____

## (b) Disagreements on "both" (2)

### meditations-cnr-064

Meditations (Montenegrin), chapter 14: THE TWELFTH BOOK

> Um je jedina stvar pod direktnom kontrolom pojedinca.

- Dino: **partially**. Aurelius govori o tri komponente čovjeka:
  - Tijelo.
  - Dah odnosno životni princip.
  - Um.
  Prve dvije su čovjekove samo u smislu da mora voditi računa o njima, dok je um jedini koji je istinski njegov.

  Međutim, izraz „pod direktnom kontrolom“ nije potpuno precizan jer ni sam um nije predstavljen kao nešto što je uvijek potpuno pod našom kontrolom.
- Daris: **supported** (no note)
- label_final: ____

### meditations-en-010

Meditations (English), chapter 2: HIS FIRST BOOK

> Antoninus records lessons from others in numbered sections, advising that meditating on the virtues of others provides joy.

- Dino: **partially**. Prva knjiga zaista bilježi vrline drugih ljudi, ali tvrdnja da razmišljanje o njihovim vrlinama pruža radost nije direktno navedena.
- Daris: **supported** (no note)
- label_final: ____

## (c) Every partially and not_supported label, by person

### Dino (7)

- **meditations-cnr-018** (own), Meditations (Montenegrin), chapter 4: THE SECOND BOOK: **partially**  
  Claim: Život je prolazan, a jedina trajna vrijednost je filozofija koja štiti unutrašnji duh od strasti i prihvata sve događaje kao prirodne.  
  Note: formulacija da filozofija štiti duh baš od strasti i da prihvata sve događaje kao prirodne predstavlja širu interpretaciju.

  Posebno je važno da izraz „jedina trajna vrijednost“ nije doslovna formulacija Aurelijusa
- **meditations-cnr-028** (own), Meditations (Montenegrin), chapter 7: THE FIFTH BOOK: **partially**  
  Claim: Duša se oblikuje mislima, a prepreke treba pretvoriti u ciljeve.  
  Note: Prvi dio je potpuno tačan. Drugi je djelimično tačan zbog formulacije „pretvoriti u ciljeve“, umjesto " u pomoć
- **meditations-cnr-060** (both), Meditations (Montenegrin), chapter 13: THE ELEVENTH BOOK: **partially**  
  Claim: Ljudima je suđeno za međusobnu korist, a većina djeluje iz neznanja.  
  Note: Da većina ljudi djeluje iz neznanja jeste jača i konkretnija tvrdnja. Knjiga govori da ljudi često griješe zato što ne razumiju šta je dobro i da postupaju pogrešno iz neznanja, ali to ne potvrđuje dovoljno jasno tvrdnju da se to odnosi na većinu ljudi.
- **meditations-cnr-064** (both), Meditations (Montenegrin), chapter 14: THE TWELFTH BOOK: **partially**  
  Claim: Um je jedina stvar pod direktnom kontrolom pojedinca.  
  Note: Aurelius govori o tri komponente čovjeka:
  - Tijelo.
  - Dah odnosno životni princip.
  - Um.
  Prve dvije su čovjekove samo u smislu da mora voditi računa o njima, dok je um jedini koji je istinski njegov.

  Međutim, izraz „pod direktnom kontrolom“ nije potpuno precizan jer ni sam um nije predstavljen kao nešto što je uvijek potpuno pod našom kontrolom.
- **meditations-cnr-066** (both), Meditations (Montenegrin), chapter 14: THE TWELFTH BOOK: **partially**  
  Claim: Univerzumom upravlja ili nužnost ili providnost.  
  Note: Aurelius ne navodi samo dvije mogućnosti, već tri:
  1. Nužnost (fate).
  2. Providnost (providence).
  3. Haos bez upravljača (chaos).
- **meditations-en-010** (both), Meditations (English), chapter 2: HIS FIRST BOOK: **partially**  
  Claim: Antoninus records lessons from others in numbered sections, advising that meditating on the virtues of others provides joy.  
  Note: Prva knjiga zaista bilježi vrline drugih ljudi, ali tvrdnja da razmišljanje o njihovim vrlinama pruža radost nije direktno navedena.
- **the-prince-cnr-008** (both), The Prince (Montenegrin), chapter 2: INTRODUCTION: **partially**  
  Claim: Radio je kao kancelar i sekretar, gdje je imao diplomatske misije u Francuskoj i kontakt sa ličnostima poput Katerine Sforce, pape Aleksandra VI i Čezare Borgije.  
  Note: Dio o kancelarskoj funkciji, Francuskoj, Caterini Sforzi i Cesareu Borgiji je potvrđen.

  Međutim, direktan kontakt sa papom Aleksandrom VI nije jednako jasno dokumentovan u navedenim biografskim izvorima. Potvrđeno je njegovo prisustvo u rimskim političkim događajima nakon Aleksandrove smrti.

### Daris (5)

- **meditations-cnr-060** (both), Meditations (Montenegrin), chapter 13: THE ELEVENTH BOOK: **partially**  
  Claim: Ljudima je suđeno za međusobnu korist, a većina djeluje iz neznanja.  
  Note: Prvi dio stoji. Knjiga kaže da iz neznanja postupaju oni koji griješe, ne većina ljudi.
- **meditations-cnr-066** (both), Meditations (Montenegrin), chapter 14: THE TWELFTH BOOK: **partially**  
  Claim: Univerzumom upravlja ili nužnost ili providnost.  
  Note: Knjiga navodi tri mogućnosti: nužnost, Proviđenje ili puku zbrku bez upravljača. Tvrdnja izostavlja treću i time tvrdi da se svemirom upravlja.
- **pride-and-prejudice-en-065** (own), Pride and Prejudice (English), chapter 40: CHAPTER XXXVIII: **partially**  
  Claim: Elizabeth says goodbye to the Collinses and returns to the Gardiners' house in London.  
  Note: U poglavlju XXXVIII London se ne pominje; da je kuća Gardinerovih u Londonu piše u drugim poglavljima.
- **the-prince-cnr-008** (both), The Prince (Montenegrin), chapter 2: INTRODUCTION: **partially**  
  Claim: Radio je kao kancelar i sekretar, gdje je imao diplomatske misije u Francuskoj i kontakt sa ličnostima poput Katerine Sforce, pape Aleksandra VI i Čezare Borgije.  
  Note: Uvod ne navodi kontakt sa papom Aleksandrom VI, samo da su mu javni život obilježili događaji proizašli iz papinih ambicija. Ostalo stoji.
- **the-prince-cnr-043** (own), The Prince (Montenegrin), chapter 22: CHAPTER XIX. THAT ONE SHOULD AVOID BEING DESPISED AND HATED: **partially**  
  Claim: Primjer Marka Aurelija pokazuje uspjeh pravednosti, dok Severus uspijeva kombinacijom snage i lukavosti.  
  Note: Dio o Severu stoji. Za Marka knjiga kaže da je dobro završio zato što je naslijedio prijesto, a ista pravednost je upropastila Pertinaksa i Aleksandra; ne zaključuje da pravednost uspijeva.
