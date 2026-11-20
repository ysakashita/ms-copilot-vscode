.PHONY: help setup setup-python setup-extension test build-extension package-extension install-extension extension server login clean

.DEFAULT_GOAL := help

help:
	@echo "make setup              - Python依存関係 + Playwright Chromium + VS Code拡張のnpm依存関係を一括インストール"
	@echo "make test               - Pythonのテストを実行(ブラウザなし)"
	@echo "make build-extension    - VS Code拡張をビルド(tsc)"
	@echo "make package-extension  - VS Code拡張を .vsix にパッケージ化"
	@echo "make install-extension  - 最新の .vsix を通常のExtentionとしてVS Codeにインストール"
	@echo "make extension          - build/package/installをまとめて実行"
	@echo "make server             - ブリッジサーバーを起動(PROFILE_DIR=.spike-profile)"
	@echo "make login              - 初回ログイン(scripts/spike_explore.py)"
	@echo "make clean              - ビルド成果物を削除"

setup: setup-python setup-extension

setup-python:
	uv sync --extra dev
	uv run --extra dev playwright install chromium

setup-extension:
	cd vscode-extension && npm install

test:
	uv run --extra dev pytest -q

build-extension:
	cd vscode-extension && npm run build

package-extension: build-extension
	cd vscode-extension && npx vsce package

install-extension: package-extension
	code --install-extension $$(ls -t vscode-extension/*.vsix | head -1)

extension: install-extension

server:
	PROFILE_DIR=.spike-profile uv run uvicorn mscopilot_bridge.server.app:app --host 127.0.0.1 --port 11434

login:
	PROFILE_DIR=.spike-profile uv run python scripts/spike_explore.py

clean:
	rm -rf vscode-extension/dist vscode-extension/*.vsix
	find . -name "__pycache__" -type d -prune -exec rm -rf {} +
