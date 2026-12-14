# Prompt za Claude Code

Nalijepi ovo u Claude Code, pokrenut u korijenu repozitorija `bookcrunchai`, na grani `feat/redesign`.

---

Radim redizajn frontenda (Track B, samo `frontend/`). Sve što treba je u `docs/redesign/`:
- `docs/redesign/HANDOFF.md`: šta se mijenja i pravila koja se ne krše. Pročitaj ga cijelog prije
  bilo kakve izmjene.
- `docs/redesign/screens/desktop/` i `docs/redesign/screens/phone/`: referentni ekrani (HTML i
  PNG). HTML je samo referenca za izgled; isti izgled napravi postojećim komponentama
  (Tailwind 4 + shadcn/ui), ne kopiraj HTML u kod.

Pravila:
1. `ReadingAnimation.tsx`, `CrunchAnimation.tsx` i keyframe-ove u `globals.css` ne mijenjaj.
2. Pristupačni nazivi koje koriste e2e testovi ostaju isti (spisak je u HANDOFF.md, odjeljak 0).
   e2e testove ne mijenjaj da bi prošli.
3. Ne diraj backend, `docs/specification.md` ni dijeljene ugovore.
4. Serif font je svjesno odstupanje od specifikacije 8.3; navedi ga u opisu PR-a.

Način rada:
- Prvo mi pokaži plan po koracima (koje fajlove mijenjaš u svakom koraku) i sačekaj da ga
  odobrim.
- Zatim radi korak po korak, sa jednim malim commitom po koraku. Redoslijed: (1) font, tokeni,
  `Logo`, zaglavlje; (2) `StatusBadge`, `BookCover`, `OptionGroup` sa varijantama
  `segmented` i `chips`; (3) Login/Register; (4) Library i `UploadDropzone`; (5) `BookView`,
  kartica knjige i tabovi; (6) `ProcessingStatus`; (7) Summary (sva njegova stanja);
  (8) Ask; (9) čitač; (10) stanja grešaka i prazna stanja.
- Poslije svakog koraka pokreni `npm run lint` i `npm run typecheck` u `frontend/` i javi mi da
  provjerim u pregledaču.
- Na kraju pokreni `npm run build` i e2e testove i napiši opis pull requesta: šta je
  promijenjeno, odstupanje od 8.3 (serif font) i šta treba provjeriti ručno.
