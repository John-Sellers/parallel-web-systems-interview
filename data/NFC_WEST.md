# NFC West dataset

The default file is [nfc_west.json](nfc_west.json). It contains 14 questions for a sports research desk, checked on **December 27, 2026**.

| Effort | Questions |
| --- | --- |
| Low — 4 | Who is the head coach of each team? |
| Medium — 2 | Who won the division in each season from 2016–2025? What were all four teams' records in 2021–2025, including each team's combined total? |
| High — 4 | List every head coach and tenure for one franchise. |
| High — 4 | Identify one franchise's most decorated eligible player and list the years of every honor in the question's checklist. |

The high-effort questions are split by team so a failure is easier to locate. The eight high-effort questions outweigh the other groups in an overall score; compare the report's effort groups as well.

## Fixed definitions

- **Current coach:** head coach on December 27, 2026. This is a dated snapshot, not a permanently current answer.
- **Completed seasons:** 2016–2025 for the ten-season question; 2021–2025 for five-season records. The 2026 season is unfinished.
- **Overall record:** every regular-season game, excluding preseason and postseason. Each team's five-season total covers 85 games. Ties stay separate from losses.
- **Franchise history:** former cities and leagues count. Begin the 49ers in 1946, Seahawks in 1976, Cardinals' league history in 1920, and Rams in 1936. Include interim/co-head coaches and return tenures. The Rams did not play in 1943.
- **Most decorated:** most career Pro Bowl selections, then most career AP first-team All-Pro selections. Eligibility requires at least one regular-season appearance for the franchise; preseason-only membership does not qualify. Count honors with every team, as you requested.
- **Honors cutoff:** annual selections through the completed 2025 NFL season, plus lifetime honors awarded by December 27, 2026. Use season years for Pro Bowls and annual awards; identify a Super Bowl's season and number. Hall of Fame years are induction calendar years.
- **Complete honors:** complete within the checklist written in the question. It covers major NFL awards and honors; it does not claim to enumerate every college, weekly, local, team or statistical distinction.

## Source checks that matter

The JSON records the reference URLs for each answer. These references document the answer key; they are not supplied to the answering model or used as a required URL match.

- [NFL final standings](https://www.nfl.com/standings/division/2025/REG) distinguish division winners from wild cards and overall records from division-only records. Each season has its own reference URL in the dataset.
- Official coaching rosters verify [San Francisco](https://www.49ers.com/team/coaches-roster/kyle-shanahan), [Seattle](https://www.seahawks.com/team/coaches-roster/head-coach-mike-macdonald/), [Arizona](https://www.azcardinals.com/team/coaches-roster/), and [Los Angeles](https://www.therams.com/team/coaches-roster/sean-mcvay).
- The [Cardinals' media guide, printed page 349](https://static.clubs.nfl.com/image/upload/cardinals/zehktcftljohlifmdrer.pdf#page=110), credits Marshall Smith in 1920 and Phil Handler/Buddy Parker as co-head coaches in 1949. Secondary lists differ on early years. The [1951 season record](https://www.profootballarchives.com/1951nflchic.html) separately identifies Handler/Cecil Isbell as interim co-head coaches. The rubric accepts an explicitly sourced explanation of genuine disagreements.
- [Seattle's all-time roster](https://www.seahawks.com/team/players-roster/all-time) confirms Jerry Rice played there in 2004. Full-career ranking can select him even though his awards were earned elsewhere.
- [Rice's Raiders biography](https://www.raiders.com/history/jerry-rice) identifies ten first-team All-Pro selections. Broader Hall of Fame biographies can combine different award selectors; the checklist asks specifically for **AP** selections.
- [Merlin Olsen's 1973 AP award record](https://www.footballdb.com/awards/ap-nfl-all-pro-team/1973) lists him on the second team. Some historical summaries give different totals, so the answer key separates AP first- and second-team selections.
- [Larry Fitzgerald's Hall of Fame profile](https://www.profootballhof.com/players/larry-fitzgerald) reflects his 2026 induction. Older articles describing him as awaiting eligibility are stale for this snapshot.

Keep the answer key separate from retrieved evidence. Missing evidence should lead to a partial answer or abstention; a model's memory is not a substitute for a cited source.
