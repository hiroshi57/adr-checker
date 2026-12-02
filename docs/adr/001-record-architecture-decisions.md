# ADR-001: 設計の決定を ADR として docs/adr に残す

## Status

Accepted

## Context

リポジトリの設計判断は、Slack・PR のコメント・各自の記憶に散らばりがちで、
「なぜこうなっているのか」が後から追えなくなる。新しく入った人も、数ヶ月後の自分も、
決定の背景を知らないまま変更して、過去の判断を無言で壊してしまう。

判断そのもの（と、その判断が守りたい保証）は長持ちする資産なので、
コードとは別に、変更履歴の残る形で1箇所に蓄積したい。

## Decision

設計上の決定を Architecture Decision Record（ADR）として `docs/adr/NNN-slug.md` に1件1ファイルで残す。
各 ADR は `## Status` `## Context` `## Decision` `## Consequences` の4節を持つ。
決定を変えるときは既存 ADR を書き換えず、新しい ADR を起こして古い方に `Superseded by ADR-NNN` を付ける。

書式が崩れていないかは [check_adr.py](../../scripts/check_adr.py) で機械的に検査する。
何を ADR に書き何を書かないか（意味の指針）は [.claude/rules/adr.md](../../.claude/rules/adr.md) に置く。

## Consequences

- 決定の背景と理由が1箇所に残り、後から辿れる。
- 決定を変えた履歴（何が何を置き換えたか）が明示的に追える。
- ADR を書く手間と、書式を保つためのレビュー／検査が増える。
- Status が `Accepted` のまま実装が別方向に進む、といったズレは検査で検出できるが、
  「Decision が仕様書になっている」ような意味のズレは人の目か LLM 判定が要る。
