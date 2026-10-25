# O1b T-20 — TikTok rounding threshold (2026-10-25)

Method: 13 public videos (3 from the spike + 10 B sent, @fptshop.official and @vutruthienhaa), opened in a real
Chromium, logged out, no VPN (the company VPN blocks tiktok.com). Each page was saved as `outerHTML`, exactly like
`capture_page`. `statsV2` from `__UNIVERSAL_DATA_FOR_REHYDRATION__ → webapp.video-detail.itemInfo.itemStruct` was
compared with the counts TikTok shows on the page (`data-e2e="like-count|comment-count|share-count"`).
`statusCode` was 0 on every page, and `stats` (int) == `statsV2` (string) on every page.

| video | play | digg | comment | share | on screen like/comment/share |
|---|---|---|---|---|---|
| …9748 | 724 | 8 | 0 | 0 | (not rendered yet) |
| …8628 | 381 | 6 | 1 | 0 | 6/1/"Chia sẻ" |
| …8340 | 389 | 4 | 0 | 0 | 4/0/"Chia sẻ" |
| …0470 | 559500 | 666 | 6 | 15 | 666/6/15 |
| …9044 | 151700 | 349 | 7 | 19 | 349/7/19 |
| …1220 | 148800 | 777 | 6 | 8 | 777/6/8 |
| …6918 | 1160 | 11 | 2 | 3 | 11/2/3 |
| …5621 | 433400 | 682 | 3 | 34 | 682/3/34 |
| …0085 | 200200 | 279 | 10 | 8 | 279/10/8 |
| …6053 | 385600 | 942 | 3 | 43 | 942/3/43 |
| …3281 | 479 | 13 | 2 | 0 | 13/2/"Chia sẻ" |
| …0292 | 418600 | **17000** | 571 | 1119 | **17K**/571/1119 |
| …9633 | 1229 | 22 | 2 | 2 | 22/2/2 |

Reading:
- Every value ≥ 100 000 ends in `00` (7/7 play counts), i.e. it is rounded to the precision of the "418.6K" display.
  `17000` shows as "17K".
- Every value < 10 000 that we could check against the screen matched it (likes 942/777/666, shares 1119), and the
  play counts 1160 and 1229 are not rounded.
- No sample lies between 10 000 and 99 999.

Decision (autonomous, conservative): `rounded_from: 10000` on views, likes, comments and shares. A true count at or
above 10 000 can only be over-flagged ⚠ (safe). A rounded count is never written as exact, because the smallest
rounded count seen is 17 000, which is above the threshold. Revisit if a 10K–100K sample shows exact digits.

Other findings:
- A channel page (`/@fptshop.official`) shows a CAPTCHA to a logged-out automated browser: it renders 0 video links.
  Video pages did not show one in 13/13 loads with a 0–6 s gap. A 200-link run still needs measuring in T-24.
- The company VPN blocks tiktok.com (curl and Chromium time out); without the VPN it returns 200.
