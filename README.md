# anthem-player

ソ連国歌ギターTAB譜をKarplus-Strong合成でWAVに書き出すツール。

- デフォルト: 初心者向けカポ3アレンジを内蔵データから再生
- `--tab`: `Soviet_Anthem.txt` のような標準チューニングASCII TABを再生

## セットアップ

```
uv init --python 3.12 anthem-player   # 既にこのフォルダがあるなら不要
cd anthem-player
uv add numpy
```

このリポジトリの main.py / pyproject.toml をそのまま置けば `uv sync` だけで動きます。

## 使い方

```
uv run main.py                        # 全フレーズ通し 60 BPM
uv run main.py --phrases 7 --loop 4   # フレーズ7を4回ループ
uv run main.py --phrases 1-4 --bpm 46 # フレーズ1〜4をゆっくり
uv run main.py --song --bpm 76        # 本来の曲構成(3回反復+エンディング)
uv run main.py --no-click             # クリック音なし
uv run main.py --tab Soviet_Anthem.txt --bpm 76
uv run main.py --tab Soviet_Anthem.txt --tab-chords --bpm 76
uv run main.py --tab-grid             # TAB列から拍グリッドへの対応を表示
uv run main.py --tab-chord-chart      # 標準チューニングTAB用コード進行を表示
```

`--tab` はデフォルトで `Soviet_Anthem.txt` 向けのリズム解釈を使います。リズムは
公式スコア(4/4・四分音符=76)と1977年録音に合わせてあります。冒頭のファンファーレは
3.5拍(直後の8分音符アウフタクトは次の段に含まれます)、以降の各段はアウフタクト+
2小節(8拍)です(段5はサビへのウォークアップ込み8.5拍、段9は3小節=12拍、最終段は
コーダ込み16拍)。拍位置は `main.py` の `ANTHEM_TAB_ATTACK_BEATS` に明示しています。
コード伴奏は `--tab-chords` で追加できます。コード進行は `main.py` の
`ANTHEM_TAB_CHORDS` に (拍, コード) 単位で明示しています。
単純にTABの横方向スペースだけで再生したい場合は `--tab-rhythm proportional` を使い、
速すぎる/遅すぎる場合は `--tab-columns-per-beat` を調整してください。

出力は `anthem_*.wav`(44.1kHz / 16bit / mono)。
