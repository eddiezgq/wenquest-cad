"""取 conda-forge 的 OpenBLAS 0.3.33（Windows），核对校验和，把 openblas.dll 放到指定文件夹。要装 zstandard。
用法：python tools/get_openblas.py <Library\\bin>。为什么换见 installer.yml 和 check_blas.py。"""
import hashlib
import io
import os
import sys
import tarfile
import urllib.request
import zipfile

import zstandard

sys.stdout.reconfigure(encoding="utf-8")                # Windows 上缺省是 cp1252，打印中文会报错
sys.stderr.reconfigure(encoding="utf-8")

NAME = "libopenblas-0.3.33-pthreads_h877e47f_0"
SHA = "104bba89eaed090ab7dd6de17376ba7c14be7f4d44807346012e50a493f18ec9"

req = urllib.request.Request("https://conda.anaconda.org/conda-forge/win-64/%s.conda" % NAME, headers={"User-Agent": "wenquest-cad build"})
data = urllib.request.urlopen(req, timeout=300).read()
if hashlib.sha256(data).hexdigest() != SHA:
    sys.exit("校验和不对")
pkg = zipfile.ZipFile(io.BytesIO(data)).read("pkg-%s.tar.zst" % NAME)
raw = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(pkg)).read()
dll = tarfile.open(fileobj=io.BytesIO(raw)).extractfile("Library/bin/openblas.dll").read()
dst = os.path.join(sys.argv[1], "openblas.dll")
if not os.path.exists(dst):
    sys.exit("没有要换的 " + dst)
with open(dst, "wb") as f:
    f.write(dll)
print("换上", NAME, len(dll))
