# ADR Kit — 設計の決定を ADR として残す（依存ゼロ）

リポジトリの設計判断を **Architecture Decision Record（ADR）** として残し、
書式を機械的に検査するための、どのリポジトリにもコピー1つで入るキット。

[regomark-adr-checker（babarot 氏）](https://zenn.dev/babarot/articles/regomark-adr-checker)
の ADR 規約と検査方針を参考にしつつ、**Go / OPA / rego / 外部パッケージに依存せず**、
Python 標準ライブラリだけの構造チェッカーで実装している（判断は ADR-002 を参照）。

---

## 何が入っているか

```
docs/adr/
  000-template.md                         # テンプレート（検査対象外・複製して使う）
  001-record-architecture-decisions.md    # 例: ADR を残すという決定そのもの
  002-dependency-free-structural-checks.md# 例: 検査を依存ゼロにするという決定
.claude/rules/adr.md                      # Claude Code/Codex が docs/adr を触るとき読む「意味」ルール
scripts/check_adr.py                      # 構造チェッカー（stdlib のみ）
adr.config.json                           # チェッカー設定（任意・なくても既定値で動く）
.github/workflows/adr-check.yml           # CI 雛形（PR ごとに検査）
tests/fixtures/adr/                        # わざと壊した ADR（チェッカーの動作確認用・コピー不要）
```

---

## 導入（別のリポジトリへ）

このリポジトリ（`adr-checker`）自体がキットの本体。別のリポジトリに入れるには、
clone してから導入先のルートで必要なものをコピーする（`$KIT` に clone 先のパス）:

```powershell
Copy-Item -Recurse $KIT/docs .
Copy-Item -Recurse $KIT/.claude .        # 既存の .claude があれば中身をマージ
Copy-Item -Recurse $KIT/.github .        # 既存の .github があれば中身をマージ
New-Item -ItemType Directory -Force scripts | Out-Null
Copy-Item $KIT/scripts/check_adr.py scripts/
Copy-Item $KIT/adr.config.json .
```

`.claude/` と `.github/` は**既存のものに上書きではなくマージ**する（`rules/adr.md` と
`workflows/adr-check.yml` を足すだけ）。`tests/fixtures/` は動作確認用なのでコピー不要。

---

## 使い方

### ローカルで検査する

```powershell
python3 scripts/check_adr.py
```

- 終了コード `0` = 違反なし / `1` = 構造違反あり / `2` = 設定・IO エラーで検査不能
- 警告（`numbering-gap` など）は終了コードに影響しない
- 別ディレクトリを見る: `python3 scripts/check_adr.py --dir path/to/adr`
- CI 用注釈形式: `python3 scripts/check_adr.py --format github`

### 新しい ADR を書く

1. `docs/adr/000-template.md` を複製し、`NNN-slug.md`（次の連番）にリネーム。
2. H1 を `# ADR-NNN: <決定の要約>` にする（NNN はファイル名と一致）。
3. `## Status` `## Context` `## Decision` `## Consequences` を埋める。
4. **何を書き何を書かないかは [.claude/rules/adr.md](.claude/rules/adr.md) に従う**
   （関数名・定数・コード片・画面項目・手順は書かない／テストは相対リンクで名指し）。
5. `python3 scripts/check_adr.py` で確認してコミット。

### 決定を変える（上書き禁止）

既存 ADR は書き換えず、新しい ADR を起こす。古い方の Status を
`Superseded by ADR-NNN`（全面）または `Partly replaced by ADR-NNN`（部分）にする。

---

## 検査ルール

### deny（CI を落とす・構造）

| rule | 内容 |
|---|---|
| `filename-format` | ファイル名が `NNN-slug.md` 形式 |
| `h1-present` / `h1-format` / `h1-number-match` | H1 が `ADR-NNN: <title>`、番号がファイル名と一致 |
| `required-sections` / `section-order` | 4節が存在し、`Status→Context→Decision→Consequences` の順 |
| `status-value` | Status 値が `Accepted`/`Rejected`/`Deprecated`/`Superseded by ADR-NNN` のいずれか（`Proposed` は不可） |
| `supersede-target-exists` / `supersede-self` | 置き換え先 ADR が実在し、自分自身でない |
| `supersede-cycle` | 置き換えの連鎖が循環していない |
| `broken-link` | **Accepted** の ADR 内の相対リンク先が実在する |
| `numbering-duplicate` | 番号の重複がない |

### warn（情報・終了コードに影響しない）

| rule | 内容 |
|---|---|
| `numbering-gap` | 番号に欠番がある |

### 検査できないこと（意味の層）

「Decision が仕様書化している」「事実と仮説が混ざっている」といった**意味のズレ**は
構造検査では捕まえられない。これは [.claude/rules/adr.md](.claude/rules/adr.md) の指針と、
人／LLM によるレビューに委ねる（元記事の LLM judge に相当する層。必要になれば別途足す）。

---

## カスタマイズ

`adr.config.json`（任意）で既定値を上書きできる:

- `dir` — ADR のディレクトリ（既定 `docs/adr`）
- `exclude` — 検査しないファイル（glob。既定 `["000-*.md"]`）
- `required_sections` — 必須節と順序
- `status_values` — 単独で使える Status 値。`Proposed` を使いたいなら
  `["Proposed", "Accepted", "Rejected", "Deprecated"]` に変える
- `warn_on_numbering_gap` — 欠番を警告するか

ルールそのものを足す／変えるときは `scripts/check_adr.py` を編集する
（元記事の regomark と違い、ポリシーファイルの差し替えではない。トレードオフは ADR-002）。

---

## 動作確認

`tests/fixtures/adr/` にわざと壊した ADR が入っている。各ルールが発火することの確認:

```powershell
python3 scripts/check_adr.py --dir tests/fixtures/adr    # 複数の error/warning が出て exit 1
```
