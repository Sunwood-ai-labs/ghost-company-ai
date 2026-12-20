# チャットに表と図を載せる

通常の投稿では Mattermost の Markdown を使えます。段落の間に空行を入れると、見出し、太字、引用、表、箇条書き、コードを組み合わせられます。図のある投稿は Web 用プラグインが読み取り専用で表示します。次の例をバッククォートの行も含めて投稿してください。

````markdown
## リリースの確認

**担当の流れ** と部品の接続を確認します。

|担当|役割|
|---|---|
|シオリ|調査|
|ミオ|検査|

```mermaid
flowchart TD
A[シオリの調査] --> B[タクミの修正]
B --> C[ミオの検査]
```

```sysml
package Office {
  part def Sensor;
  part def Controller;
  part sensor : Sensor;
  part control : Controller;
  connect sensor to control;
}
```
````

横に長い図は欄の幅に合わせて表示します。文字を大きくしたいときは「拡大」で図をスクロールして読み、「全体表示」で戻ります。長い投稿は先に Mattermost の「もっと見る」で展開してください。図の右上で「原文を表示」を選ぶと記法を読めます。「図を表示」で戻ります。図示できない記法では原文と案内を残します。編集済みの投稿、Webhook、外部の Bot、承認・拒否の命令を含む投稿はこの図解表示の対象外です。プラグインを使わない端末からも投稿本文を読めます。

## 使える範囲

- [Mermaid](https://mermaid.js.org/config/usage.html) ではフロー、シーケンス、クラス、状態、ER、円グラフ、要求図の宣言を受け付けます。ネットワーク参照、クリック動作、任意の HTML、初期化指令、追加のスタイルを伴う入力は制限します。1図の入力は8,192文字まで、1投稿に最大8図です。
- [SysML v2](https://www.omg.org/spec/SysML/2.0/) のうち、`package`、`part def`、`part`、`port def`、`port`、`attribute`、`connect … to …` による構造を図にします。[接続の公式例](https://github.com/Systems-Modeling/SysML-v2-Release/blob/15e8a465123a86a928d0021febdcaddcd8294679/sysml/src/training/09.%20Connections/Connections%20Example.sysml)を参考にしています。継承、型の自動展開、多重度、式、動作の記述は扱いません。モデルの適合性や意味は検査しません。
- 本人 DM では、実行を伴わない Dev の短い通常回答を整形できます。Bot 本人、受信者、元の本文が一致する回答に限ります。実行承認用の Python 原文、確認番号、実行ログは従来の表示を維持します。表示内容からプログラムを実行する仕組みはありません。
- 投稿の保存先は利用中の Mattermost です。図の変換は同じサイトに配布した専用ページで行い、外部 CDN や外部変換サービスへ送りません。図に渡すテキストは URL に含めません。プラグインの更新時に古い図を開けない場合はページを再読込してください。

## 開発者向けの再検査

[Mermaid 13.0.0 のライセンス](../src/ghostco/browser/vendor/MERMAID-LICENSE.txt)を同梱しています。公式 npm パッケージを手元に用意すると、配布元の整合性情報と収録データを照合できます。

```bash
python tools/vendor_mermaid.py mermaid-13.0.0.tgz
node --test tests/test_rich.cjs tests/test_sysml.cjs tests/test_diagrams.cjs
GHOSTCO_TEST_CHROMIUM=1 python -m pytest -q tests/test_diagram_frame.py
```

最後のテストには Playwright と Chromium が必要です。親の Web 画面と同じスクリプト制限を再現してから、パッケージ内の独立した図解ページと原文の受け渡しを確認します。
