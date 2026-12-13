# The data

Eight real solicitations from SAM.gov, the US government's public contracting site. They were downloaded from the public site on 2026-11-13 and 2026-11-15 without a login, and the attachments are byte-for-byte what the government published. `SHA256SUMS.json` lists each file's checksum.

Each folder is named after the solicitation number on its SAM.gov notice and contains:

| Path | What it is |
|---|---|
| `attachments/` | Every public file attached to the notice, unmodified, with its original name. |
| `notice.json` | The notice record: title, notice type, dates, set-aside and codes, contacts, the description text from the notice page, and the list of attachments with the date each was posted. We built this file from SAM.gov's public data; the values are the government's. |

| Folder | Notice title | Files | Notice page |
|---|---|---:|---|
| `140A2326Q0259` | DELL PRO TOWER PLUS DESKTOP | 4 | https://sam.gov/opp/1151370e5e41470f97d5b510683b5a4b/view |
| `2031JW26Q00082` | Palo Alto Unit 42 Public Sector Expertise on Demand Subscription | 6 | https://sam.gov/opp/33d131a3f6b54a05b790a94b3c2e316d/view |
| `36C24526Q0502` | DA10--Robotic Surgical neurology equipment, install, deinstall,  and software solutionRFQ | 4 | https://sam.gov/opp/fb7bb447f67e4d54999dd1610514cfa6/view |
| `36C25626Q1283` | 6515--BCMA Barcode Scanners  Cancellation Amendment  See attached/Within for details. | 6 | https://sam.gov/opp/7a59260f92884c3fa4a0db6120853376/view |
| `36C26226Q1184` | Q522--Teleradiology Interpretation Services | 4 | https://sam.gov/opp/95f3ea7083d64d4489c3f33fe2974ec9/view |
| `70Z02326Q72130001` | Forensic Laptops | 4 | https://sam.gov/opp/c649a408b5f24a8fa2694771845c1697/view |
| `7571TE26Q00072` | IHS- Cisco Network Hardware and Software | 3 | https://sam.gov/opp/6a6a6fb49c554c64a7240e3b917faccc/view |
| `FA460026Q0077` | Spectrum Analyzer | 2 | https://sam.gov/opp/0ab17b3974b6475e9071778c0b8b35a4/view |

## Things to know

- **These solicitations are closed.** Their deadlines have passed. Treat each one as if it had just arrived.
- **Nothing has been cleaned up.** File names, typos, scans, leftover template text and contradictions are all the government's own.
- **Some attachments a document refers to may not be in the package.** If the government didn't publish a file, or removed it, you don't have it.
- **Sizes vary a lot.** The longest files are over 100 pages; the shortest is one.
- **Don't contact anyone named in these documents.** They are real government employees and these purchases are over.
