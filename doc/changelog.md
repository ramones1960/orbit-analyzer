# Orbit Analyzer - Change Log (修正履歴)

本プロジェクトにおける主な修正・変更内容は以下の通りです。

## 2026-03-14 (本日)

### 1. 大気モデル高度制限への対応 (Atmosphere Model Altitude Fix)
*   **修正箇所:** `src/orbit_engine/propagator.py`
*   **修正内容:**
    *   高度が100km以下に低下した際、Jacchia-Roberts等の大気モデルが例外をスローしてアプリがクラッシュする問題を修正。
    *   例外をキャッチし、ログに「再突入検知 (Re-entry detected)」と記録した上で、計算をその時点で正常終了するように変更。これにより、クラッシュせずにそこまでの軌道データを表示可能になった。

### 2. 再実行時の安定性向上 (Application Re-execution Stability Fix)
*   **修正箇所:** `src/orbit_engine/propagator.py`
*   **修正内容:**
    *   計算を一度完了した後、再度「RUN」を実行するとGMAT内部でオブジェクト名の競合が発生し、アプリが異常終了する問題を修正。
    *   各実行ごとに一意なID（Timestampベース）を生成し、Spacecraft, ForceModel, Propagator 等のすべてのGMATオブジェクト名に付与する仕組みを導入。
    *   GMATのグローバルレジストリ内での名称衝突を回避し、連続した再計算の安定性を確保した。

### 3. 仕様書および実装方針の策定
*   **作成箇所:** `doc/specification.md`, `doc/implementation_policy.md`
*   **内容:**
    *   GMAT Python API と Plotly を組み合わせた軌道解析システムの要件定義。
    *   GUIとロジックを分離（API化）したアーキテクチャ設計。
    *   「赤と黒」を基調としたカラーテーマ設定およびユーザーカスタマイズ機能の規定。

### 4. その他・環境整備
*   **修正箇所:** `requirements.txt`
*   **内容:** `pyyaml` 等の不足していた依存ライブラリの追加。
