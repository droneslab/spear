#!/bin/bash
set -eu
cd "$(dirname "$0")"
node_modules/.bin/esbuild src/app.js --bundle --format=esm --outfile=site/app.js --minify
