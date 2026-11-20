.PHONY: help setup setup-python setup-extension test build-extension package-extension install-extension extension server login clean

.DEFAULT_GOAL := help

# uvが無い場合は PYTHON (既定: python3, 3.11以上) で venv を作って動かす。
# 例: make setup-python PYTHON=/opt/homebrew/bin/python3.12
PYTHON ?= python3

help:
	@echo "make setup              - Python依存関係 + Playwright Chromium + VS Code拡張のnpm依存関係を一括インストール"
	@echo "make test               - Pythonのテストを実行(ブラウザなし)"
	@echo "make build-extension    - VS Code拡張をビルド(tsc)"
	@echo "make package-extension  - VS Code拡張を .vsix にパッケージ化"
	@echo "make install-extension  - 最新の .vsix を通常のExtentionとしてVS Codeにインストール"
	@echo "make extension          - build/package/installをまとめて実行"
	@echo "make server             - ブリッジサーバーを起動(既定では \$$HOME/.spike-profile を使用)"
	@echo "make login              - 初回ログイン(scripts/spike_explore.py)"
	@echo "make clean              - ビルド成果物を削除"
	@echo ""
	@echo "uv (https://docs.astral.sh/uv/) があれば使うが、無くても PYTHON=$(PYTHON) (3.11以上) + pip で動く"

setup: setup-python setup-extension

setup-python:
	@if command -v uv >/dev/null 2>&1; then \
		uv sync --extra dev; \
	else \
		$(PYTHON) -m venv .venv; \
		.venv/bin/pip install --upgrade pip; \
		.venv/bin/pip install -e ".[dev]"; \
	fi
	.venv/bin/playwright install chromium

setup-extension: vscode-extension/node_modules

vscode-extension/node_modules:
	cd vscode-extension && npm install

test:
	.venv/bin/pytest -q

build-extension: vscode-extension/node_modules
	cd vscode-extension && npm run build

package-extension: build-extension
	cd vscode-extension && npx vsce package

install-extension: package-extension
	code --install-extension $$(ls -t vscode-extension/*.vsix | head -1)

extension: install-extension

server:
	.venv/bin/uvicorn mscopilot_bridge.server.app:app --host 127.0.0.1 --port 11434

login:
	.venv/bin/python scripts/spike_explore.py

clean:
	rm -rf vscode-extension/dist vscode-extension/*.vsix
	find . -name "__pycache__" -type d -prune -exec rm -rf {} +
