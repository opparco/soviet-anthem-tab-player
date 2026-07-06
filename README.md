# anthem-player

ソ連国歌ギターTAB譜(`Soviet_Anthem.txt`)をKarplus-Strong合成でWAVに書き出すツール。
リズムは公式スコア(4/4・四分音符=76)と1977年録音に合わせてあります。

## セットアップ

```
uv init --python 3.12 anthem-player   # 既にこのフォルダがあるなら不要
cd anthem-player
uv add numpy
```

このリポジトリの main.py / pyproject.toml をそのまま置けば `uv sync` だけで動きます。

## 使い方

```
uv run main.py                        # タブ譜を76 BPMでWAVに書き出し
uv run main.py --bpm 60 --loop 2      # ゆっくり2回繰り返し
uv run main.py --tab-chords           # コードストラム伴奏を追加
uv run main.py --tab-retab            # リズム正確なグリッドでTABを再組版して表示
uv run main.py --no-click             # クリック音なし
```

冒頭のファンファーレは3.5拍(直後の8分音符アウフタクトは次の段に含まれます)、
以降の各段はアウフタクト+2小節(8拍)です(段5はサビへのウォークアップ込み8.5拍、
段9は3小節=12拍、最終段はコーダ込み16拍)。拍位置は `main.py` の
`ANTHEM_TAB_ATTACK_BEATS` に明示しています。
コード進行は `ANTHEM_TAB_CHORDS` に (拍, コード) 単位で明示しています。

`--tab-retab` は復元した拍グリッドでTABを再組版します(1マス=16分音符、
1拍=8桁、1小節=32桁)。桁位置がそのまま音価になるので、元のTABでは
読み取れなかった付点リズムが紙面上で確認できます。
`uv run main.py --tab-retab > Soviet_Anthem_retab.txt` でファイルに保存できます。

出力は `anthem_*.wav`(44.1kHz / 16bit / mono)。
