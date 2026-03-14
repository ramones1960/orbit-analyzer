# GMAT Python API 軌道解析ツール 仕様書

## 1. 概要 (Overview)
本仕様書は、GMAT (General Mission Analysis Tool) のPython APIを活用し、高精度な衛星軌道の伝搬計算を行い、計算結果から得られる軌道諸元をPlotlyによってインタラクティブに可視化する「軌道解析ツール」の開発要件を定義する。
本ツールはユーザーが任意に軌道計算の条件（フォースモデルやマヌーバ等）を変更できる柔軟性を持ち、直感的なデータ把握を可能とすることを目的とする。

## 2. システム構成・機能要件

### 2.1. 軌道伝搬計算機能 (Orbit Propagation)
GMAT Python APIをコアエンジンとし、精密な数値積分を実行する。

*   **伝搬器 (Propagator) の設定**
    *   **積分手法の選択:** RungeKutta89, PrinceDormand78, AdamsBashforthMoulton 等の多様な積分器から選択可能とする。
    *   **ステップ制御:** 初期ステップ幅 (Initial Step Size)、最小ステップ幅 (Min Step)、最大ステップ幅 (Max Step)、または固定ステップ幅を指定可能とする。
    *   **伝搬終了条件:** 経過時間 (Elapsed Sec/Days)、指定エポック到達、特定の軌道イベント(近地点通過等)など、柔軟な停止条件を設定可能とする。

*   **フォースモデル設定 (Force Model Configuration)**
    解析対象の軌道(LEO, GEO, 深宇宙など)に応じて、考慮すべき外力(摂動)を個別に有効化/無効化 (ON/OFF) できる機能を持つ。
    *   **地球重力場 (Primary Body Gravity):** JGM-2, JGM-3, EGM-96, GGM02C 等のモデル選択、および重力ポテンシャルの次数 (Degree)・位数 (Order) の指定。
    *   **大気抵抗 (Atmospheric Drag):** MSISE90, JacchiaRoberts, HarrisPriester 等の大気モデルの選択。衛星の抗力係数(Cd)、基準面積(Drag Area)、質量に基づく影響の算出。
    *   **第三体摂動 (Point Masses / Third Body Gravity):** 太陽、月、およびその他の惑星(木星や金星など)の重力影響の選択的な追加。
    *   **その他の力:** 太陽輻射圧 (SRP)、地球の潮汐力 (Solid Tide, Ocean Tide)、相対論効果を含む設定の選択機能。

### 2.2. マヌーバ・制御設定機能 (Maneuver Integration)
*   **インパルスマヌーバ (Impulsive Burn):**
    *   瞬時的な速度増分($\Delta V$)を与えるマヌーバの設定と実行。
    *   適用座標系 (VNB座標系, J2000等)、実行タイマー/エポック、および $\Delta V$ 成分 ($\Delta V_x, \Delta V_y, \Delta V_z$) の定義。
    *   軌道伝搬シーケンス内に、複数回のマヌーバをスケジュールとして組み込む(Mission Sequence)機能。

### 2.3. データ算出・抽出機能 (Data Extraction)
時系列で変化する衛星の状態を計算ストリームから取得し、プログラム内で処理可能な形式(Pandas DataFrame等)で保持する。

*   **状態ベクトル (State Vector):** 位置 (X, Y, Z)、速度 (Vx, Vy, Vz)。
*   **軌道要素 (Orbital Elements):** ケプラー軌道6要素 (SMA, ECC, INC, RAAN, AOP, TA) など。
*   **地上投影データ (Ground Track Data):** 直下点緯度 (Latitude)、直下点経度 (Longitude)、高度 (Altitude)。
*   **幾何学的・日照条件データ:** ベータ角 (Beta Angle: 太陽方向ベクトルと軌道面のなす角)、太陽フェーズ、食の有無(Eclipse flag)。

### 2.4. データ可視化機能 (Visualization via Plotly)
取得した軌道データを基に、PythonのPlotlyライブラリを用いてインタラクティブなグラフを生成する。

*   **3D 軌道プロット (3D Orbit Visualization):**
    *   地球(あるいは中心天体)を中心とした3D直交座標系上での衛星軌道の描画。
    *   マヌーバ起爆点や特筆すべき軌道イベント地点のマーカー表示。
*   **2D グラウンドトラック図 (2D Ground Track):**
    *   地球の地図投影図(Mercator等)に対して、時系列の直下点緯度・経度をプロット。
*   **時系列データグラフ (Time-Series Plots):**
    複数の subplot を用い、横軸を時間 (UTCG等) として以下のパラメータの推移をプロットする。
    *   ベータ角の時間推移。
    *   軌道高度・半長径の変化(マヌーバ前後での変動確認など)。
    *   各軌道要素 (SMA, ECC, INC ...) の推移。
    *   グラフ内でズームやパン、データ値のホバー表示が可能なインタラクティブ構成とする。

## 3. 非機能要件 (Non-Functional Requirements)
*   **実行環境:** Python 3.8〜 (GMAT Python API がサポートするバージョン)、Plotly, Pandas 等。必要に応じてGMATシステム本体へのパス設定が含まれる。
*   **コンフィギュレーション分離:**
    *   設定項目 (フォースモデル、衛星初期パラメーター、マヌーバ、Plot設定等) は、YAMLやJSON等の外部設定ファイルから容易に読み込み・変更ができるような基本設計とする(Hardcodeの排除)。
*   **実行速度と精度:** GMATのC++バックエンドをそのまま利用するため精度の保証はGMATの仕様に準ずる。長期間の軌道伝搬など大量のデータをプロットする場合、Plotlyのデータ間引き処理等を検討し描画レスポンスを確保する。

## 4. 追加提案される基本解析機能 (Proposed Standard Analysis Features)
軌道伝搬と基本的な可視化に加え、実用的な「軌道解析ツール」として以下の機能の追加を提案します。

### 4.1. 可視性・交信可能時間解析 (Visibility & Access Analysis)
特定の地上局や他の衛星との通信可能なタイミングと時間を計算します。
*   **地上局の設定:** 緯度、経度、高度、および最小仰角(Minimum Elevation Angle)の定義。
*   **AOS/LOSの算出:** 衛星が地上局の可視範囲に入る時刻(AOS: Acquisition of Signal)と出る時刻(LOS: Loss of Signal)、および最大仰角とその時刻の算出。
*   **可視帯のプロット:** 2Dマップ上への地上局可視円(センサカバレッジ)の描画や、時系列グラフ上での通信可能時間のハイライト表示。

### 4.2. 日陰・日照時間解析 (Eclipse & Lighting Analysis)
バッテリの充放電サイクルや熱設計に不可欠な、衛星が地球の影に入る時間の解析を行います。
*   **Penumbra / Umbra の区別:** 半影(Penumbra)と本影(Umbra)の各通過時刻および継続時間の正確な算出。
*   **日照率の算出:** 各軌道周回における日照時間と日陰時間の割合の統計。

### 4.3. 軌道減衰・寿命解析 (Orbit Decay & Lifetime Analysis)
大気抵抗による高度低下を予測し、軌道上寿命を推定します。
*   **長期間伝搬:** 数ヶ月〜数年単位での平均的な軌道高度低下トレンドの計算。
*   **太陽活動の考慮:** 太陽フラックス(F10.7)や地磁気インデックス(Kp)などの宇宙天気パラメータの変動を考慮した減衰シミュレーション。

### 4.4. 軌道イベント検出・レポート生成 (Event Detection & Reporting)
伝搬中に発生する特定の幾何学的条件やイベントを自動で検出し、一覧化・出力します。
*   **イベントリスト:** 赤道離脱点(Ascending/Descending Nodes)、近地点/遠地点通過、マヌーバ実行開始/終了、AOS/LOS、本影突入/退出の時刻をログ化。
*   **サマリレポート:** CSVまたはHTMLフォーマットでのミッションタイムラインのレポート自動生成機能。
