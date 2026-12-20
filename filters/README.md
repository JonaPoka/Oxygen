# Filter lists

The lists Oxygen uses to block ads and trackers:

| File | Oxygen menu switch | Source |
| --- | --- | --- |
| `easylist.txt` | Ad blocking | https://easylist.to/easylist/easylist.txt |
| `easyprivacy.txt` | Tracker blocking | https://easylist.to/easylist/easyprivacy.txt |

They are unmodified copies; the header of each file has its version and date.

## Licence

The lists are by [The EasyList authors](https://easylist.to/) and are dual
licensed under the GPL 3.0 (or later) and
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) (or later).
Oxygen uses them under CC BY-SA. `LICENSE` and `README.chromium` put the
attribution on the browser's `chrome://credits` page.

## Updating

Oxygen makes no background requests, so the browser never downloads lists by
itself: they are updated here and ship with the next release.

```powershell
.\.venv\Scripts\python.exe scripts\update_filters.py   # download and check the current lists
.\.venv\Scripts\python.exe scripts\apply_filters.py    # copy them into the source tree
```

`scripts/build.py` runs the second step when it prepares a new source tree.

The build compiles each list into a binary index that is packed into the
browser. Not every rule can be used: cosmetic rules, regular expressions and
options such as `$popup`, `$redirect` and `$csp` are left out. After a build,
`out/Default/gen/chrome/browser/oxygen/privacy/filtering/*_report.txt` says how
many rules were kept and what the others needed. Then run the tests, which check
the new lists against well-known sites:

```powershell
.\.venv\Scripts\python.exe scripts\build.py --stage compile --targets oxygen_filter_engine_unittests
O:\src\out\Default\oxygen_filter_engine_unittests.exe
```
