# CooNet — scenarij izlaganja (timeline)

Ciljano trajanje: **~20 min ukupno (uključujući demo)** + pitanja.
Oznake: **[EKRAN]** što je na projektoru · **[RADNJA]** što fizički radiš · **[GOVOR]** okosnica.

> **Demo je pripremljen unaprijed** (`dashboard/sentiment.html`); uživo se demonstrira samo brzi
> agentski upit „što se danas događa". Slajdovi su natuknice — objašnjenja govoriš iz **govorničkih
> bilješki** (Presenter View), ne pišu na projektoru.

---

## Pred-let (prije početka)
- [ ] `dashboard/sentiment.html` već generiran i otvara se.
- [ ] CooNet u pregledniku, ulogiran, na **Dashboard**.
- [ ] Claude Code u repozitoriju CooNet, MCP `coonet` spojen; isprobaj upit jednom prije.
- [ ] Prezentacija u Presenter View.
- [ ] Uskladi brojku: live `get_stats` ~114k članaka, slajd 18 (iz rada) 154 760 — reci da je razvojna instanca ili preskoči poziv.

---

## Faza 1 — Uvod (~2.5 min)

| Vrijeme | Slajd | Okosnica |
|---|---|---|
| `0:00–0:20` | **1 · Naslovnica** | Predstavljanje; CooNet + naglasak na *LLM*/*MCP*. |
| `0:20–1:20` | **2 · Zadatak** | Prikupljanje → *NER* → analitika → dostupno drugim alatima (*REST* + *MCP*). |
| `1:20–2:10` | **3 · Motivacija (N1Scraper)** | Jedan portal, ručno, krhko → pouka: otpornost + proširivost. |
| `2:10–2:40` | **4 · Od pouke do CooNeta** | Inženjerske + *LLM* prakse. |

## Faza 2 — Teorija (~5.5 min)

| Vrijeme | Slajd | Okosnica |
|---|---|---|
| `2:40–3:20` | **5 · Zašto monitoring medija** | važnost danas; ključne riječi ne hvataju kontekst → *NLP*/*LLM*. |
| `3:20–4:10` | **6 · Izvori: RSS i sitemap** | RSS = klizni prozor najnovijeg; sitemap = širi obuhvat + datumi; prednosti/mane; sitemap preferiran. |
| `4:10–5:00` | **7 · Scraping i NER** | scraping: nestrukturirano→strukturirano; NER: entiteti, hrvatski padeži → lematizacija. |
| `5:00–5:45` | **8 · LLM: kako vidi informacije** | tokeni, kontekst (prozor), halucinacije → sloj nad strukturiranom bazom. |
| `5:45–6:30` | **9 · MCP i skill** | MCP opisuje alate (ne endpoint); zašto ga LLM zove; *stdio*/*SSE*; što je skill. |
| `6:30–7:15` | **10 · Pouzdana i jeftina obrada** | context window ograničen/skup; subagenti (fan-out); *context management*. |
| `7:15–8:00` | **11 · Sentiment, usporedba, interpretacija** | ton prema akteru; usporedba portala = pristranost; frekvencija ≠ važnost, supojavljivanje ≠ odnos. |

## Faza 3 — Kako CooNet to radi (~2.5 min)

| Vrijeme | Slajd | Okosnica |
|---|---|---|
| `8:00–9:00` | **12 · Arhitektura** | slojevi kao u radu; baza = središnji čvor. |
| `9:00–9:50` | **13 · Otkrivanje izvora + samoizlječenje** | sitemap→RSS pričuva; **TCP proba 1.1.1.1** (mrtva mreža ≠ mrtav URL); auto-upis `feed_url`. |
| `9:50–10:40` | **14 · Ručna obrada + `is_quality`** | K(e) = tri uvjeta: pokrivenost, jezični šum ¬N(e), naslovi p(e)→h≥τ. |

## Faza 4 — Demo (~5.5 min)

### Slajd 15 · Uživo: što se danas događa — `10:40 – 14:00`
- **[RADNJA]** CooNet: brzo prođi **Dashboard (Trending Now) → Trendovi → Ručna obrada → Graf entiteta → MCP Connect**.
- **[RADNJA]** Claude Code, pitaj:
  > „Koristi CooNet MCP. Što se danas u hrvatskim vijestima zanimljivo dogodilo? Tko su glavne osobe i s kim se najčešće spominju zajedno?"
- **[GOVOR]** Agent zove `get_stats`, `get_entity_mentions`, `get_articles_by_entity`/co-occurrences → odgovor u sekundama. Ne pretražuje web, nego **ručno obrađenu bazu**; sljedivo do članaka.
- **[SAVJET]** Usmjeri na *glavne osobe/teme*, ne „najnovije" (inače lifestyle jednog portala).

### Slajd 16 · MCP: brzo + duboko — `14:00 – 15:00`
- **[GOVOR]** Dvije razine: brzo/uživo (upravo viđeno) i duboko/pripremljeno (sentiment skill, fan-out subagenti, ~12 min → unaprijed).

### Slajd 17 · Sentiment dashboard — `15:00 – 16:30`
- **[RADNJA]** Otvori **pripremljeni** `dashboard/sentiment.html`.
- **[GOVOR]** Ton po političaru; tjedni trend; **heatmap portal × osoba** (pristranost); citati. Radi jer MCP izlaže ručno obrađene podatke i jer je sentiment vezan uz entitet.

## Faza 5 — Kraj (~2 min)

| Vrijeme | Slajd | Okosnica |
|---|---|---|
| `16:30–17:15` | **18 · Evaluacija** | *NER* F1 83,5 %, ekstrakcija 93,9 % (uskladi broj članaka s live bazom). |
| `17:15–18:30` | **19 · Zaključak + Pitanja** | doprinos (`coonet-mcp`), ograničenja, budući rad; „Hvala — pitanja?" |

*(~18.5 min + prijelazi ≈ 20 min; ostatak za pitanja.)*

---

## Ako nešto pođe po zlu
- **MCP/mreža ne radi uživo (sl. 15):** ostani na sl. 16 (dijagram) i odmah pokaži pripremljeni `dashboard/sentiment.html`.
- **Live `get_stats` ≠ slajd 18:** reci da je razvojna instanca baze.
- **Kasniš:** skrati teoriju (spoji 9+10 usmeno) ili sl. 18 u zaključak; demo ne skraćuj.
- **Pitanje `is_quality` kod vs rad:** pratimo formulu iz rada; ako se kod ponaša drukčije, poznata razlika.
