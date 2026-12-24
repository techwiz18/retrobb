- `Guard::refererPath()` is now the only reader of `HTTP_REFERER`: the report
  queue chrome/return path and the skin/theme switcher go through it, and
  `guardcheck` fails on any other read (#160).
