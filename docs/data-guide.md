# Data guide

## Tables

| Table | One row for each |
|---|---|
| `elections` | Election, with the site's own totals |
| `constituencies` | Constituency in an election |
| `candidates` | Candidate in an election: party, age, education, cases, total assets |
| `declarations` | Asset or liability cell: item by owner (self, spouse, dependents, total) |
| `criminal_cases` | Pending or convicted case |
| `charge_summary` | Charge type, with a count |
| `income_tax_returns` | Year of declared income, by family member |
| `candidate_facts` | Profession, income source or government contract line |
| `other_elections` | Earlier election by the same person, as listed on the page |
| `electoral_bonds` | Party or donor total |
| `bond_donations` | Donor and amount for each party |
| `table_rows` | Raw table row from party finance and election expense pages |
| `pages` | Page the crawler knows about, with its saved copy |
| `sections` | Section on the crawler page |

`candidates` and its detail tables are joined on `election_slug` and `candidate_id`.
`person_group_id` links one person across elections.

## Things to know

- Amounts are in rupees. Each has a status: `value`, `nil`, `blank`, `bad_scan` (ADR was unsure of the figure),
  `not_given` (listed without a value), `hidden` or `unparsed`. Don't read a missing amount as zero.
- In `declarations`, a family member with no row for an item declared Nil. The item's `total` row is always there.
- `declarations` holds the affidavit's total rows beside the item rows. Don't add both.
- `candidates.assets_match` says whether every asset row was read and the tables explain the headline total. `false` is worth a look at the page.
- Newer pages give two totals per asset table in `declarations`: the one the candidate declared ("as per Affidavit") and one the site calculated from the rows. They often differ, because candidates add up wrongly. `candidates.total_assets` follows the declared one, or the calculated one where nothing was declared.
- Some older pages label insurance "Not counted in total assets". Leave those rows out when adding up assets.
- `candidates.readability` holds ADR's note on each part of the affidavit. No cases beside "Page Missing" doesn't mean a clean record.
- The site's lists and candidate pages can differ slightly, for example when a list leaves out government dues. We store the candidate page.
- Spouse and dependent figures concern private individuals. Take care before publishing them.

## How hidden data is read

The site writes some tables and list rows with a script. The crawler opens its saved copy in an invisible Microsoft Edge,
lets that script run, and reads the finished page. All other requests are blocked, so this puts no load on the site.
