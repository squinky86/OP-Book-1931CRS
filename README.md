# Church and Revival Songs (1931)

A preservation and restoration dataset for *Church and Revival Songs*, compiled
by Will W. Slater, prepared for [OpenPsalm](https://openpsalm.com/). It contains
the unchanged University of Arkansas scan and **84 ordered AVIF reading views**.
Two views retain overlapping leaves, including the upper songs and exposed
lower fragments. The count of 84 reading views does not imply that 84 complete
physical leaves survive.

Use [metadata/pages.json](metadata/pages.json) to read the pages in sequence.
Each entry supplies a stable ID, description, source PDF view, dimensions and
checksums. The [original PDF](original/M2198.S53_S58_1931.pdf) is the source
download. The AVIF files are restored reading images at their native restored
dimensions.

| Path | Contents |
| --- | --- |
| `original/` | Unchanged 43-view source PDF |
| `pages/0001.avif`–`pages/0084.avif` | Ordered reading images |
| `metadata/` | Book, page and historical repair-source records |
| `checksums/` | SHA-256 manifest for distributed binary files |
| `restoration/recipe.json.gz` | Recorded processing parameters and geometry |
| `restoration/sources/` | Two historical images used for localized repairs |
| `scripts/` | Reproduction runner and image-processing helpers |
| `tests/` | Cleanup and geometry tests |

The restoration separates page spreads, removes scan borders, corrects measured
staff curvature and uses documented historical-source pixels to repair selected
tears. Missing music or words are not invented. Remaining abrasion and the
limits of the exposed lower fragments are described in [RESTORATION.md](RESTORATION.md).

Check file integrity with `sha256sum -c checksums/SHA256SUMS`. After installing
the dependencies described in RESTORATION.md, also verify decoded images:

```bash
python scripts/restore.py --verify
```

The original PDF SHA-256 is
`ce9196a21548965345a318e125dc86e30c31432feeeea1a9317db617d060f669`.

We gratefully thank **Special Collections, University of Arkansas Libraries,
Fayetteville**, and especially **Casiday Long, MLIS, Research Services Coordinator**,
for preserving the book and providing these scans. They were delivered on
October 27, 2026, under transaction 50948. Further source credits appear in
[ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md).

Suggested historical citation: Slater, Will W., compiler. *Church and Revival
Songs: A Superior Collection of Gospel Songs for Use in Sunday Schools, Church
Worship and Revival Meetings*. Fort Smith, Arkansas: The Slater Music Company;
Wichita, Kansas: The Christian Worker Publishing Company, 1931.
[University of Arkansas catalog record](https://onesearch.uark.edu/permalink/01UARK_INST/mf9901/alma991025444849707336).
The edition year is owner-confirmed; both publishers appear on the title page.

> Special Collections, University of Arkansas Libraries, Fayetteville.

The historical edition is public domain in the United States from January 1,
2027. Contributor-owned restoration work, metadata, documentation and scripts
are dedicated under CC0; see [LICENSE.md](LICENSE.md).
The metadata supports the G1 schema work for
[OpenPsalm 3.0.0](https://github.com/squinky86/OpenPsalm/milestone/1); its consumer
contract is provisional, and website integration remains separate work.
