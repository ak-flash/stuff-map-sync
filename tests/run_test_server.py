"""Run the genuine service in a disposable directory for browser/mobile tests."""
import argparse
import os
import sys
import tempfile
from pathlib import Path

import uvicorn


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    with tempfile.TemporaryDirectory(prefix='stuffmap-sync-e2e-') as root:
        os.environ.update(STUFFMAP_SYNC_TOKEN='stuffmap-disposable-e2e-secret', STUFFMAP_SYNC_DATA_DIR=root,
                          STUFFMAP_SYNC_PHOTOS_DIR=str(Path(root) / 'media'),
                          STUFFMAP_SYNC_ALLOWED_HOSTS=f'localhost,127.0.0.1,{args.host}')
        uvicorn.run('app.main:app', host=args.host, port=args.port, access_log=False)


if __name__ == '__main__':
    main()
