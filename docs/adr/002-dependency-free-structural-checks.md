# ADR-002: ADR の構造検査は依存ゼロで行う

## Status

Accepted

## Context

ADR を書式どおりに保つには機械的な検査が要る。参考にした regomark は
Markdown 解析 + OPA/rego による強力な検査を提供するが、Go バイナリ・mise・
rego ポリシーの学習コストと、CI での LLM judge ジョブという依存を持ち込む。

このキットは「どのリポジトリにもコピー1つで入る」ことを優先したい。
検査対象は ADR の構造（節・Status 値・採番・置き換え参照・リンク切れ）であり、
これらは正規表現と標準ライブラリだけで十分に判定できる。

## Decision

構造検査は Python 標準ライブラリだけで書いた [check_adr.py](../../scripts/check_adr.py) で行い、
Go・OPA・rego・外部パッケージに依存しない。CI は
[adr-check.yml](../../.github/workflows/adr-check.yml) から同スクリプトを呼ぶだけにする。

意味検査（Decision が仕様書化していないか等）は構造検査に混ぜず、
`.claude/rules/adr.md` の指針と人／LLM レビューに委ねる。将来必要になれば別レイヤーで足す。

## Consequences

- `python3 scripts/check_adr.py` だけで動く。導入・CI 設定が軽い。
- rego の表現力（複雑な意味ルールの宣言的記述）は得られない。
- ルールを足すときはスクリプト本体を編集する（ポリシーファイルの差し替えではない）。
- 依存が少ないぶん、検査の網羅性はこちらの実装の正しさに依存する。
