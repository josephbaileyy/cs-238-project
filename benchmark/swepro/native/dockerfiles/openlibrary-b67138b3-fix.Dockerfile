FROM cs238n/openlibrary-b67138b3
# lxml 4.9.1 has no cp311 aarch64 wheel; its source build needs zlib headers (absent in Scale's package list, which never compiled it)
RUN apt-get update && apt-get install -y zlib1g-dev && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir --no-deps --force-reinstall lxml==4.9.1 && python -c "import lxml.etree as e; print('lxml', e.LXML_VERSION)" && find /usr/local/lib/python3.11/site-packages/lxml -name '*x86_64*' | wc -l
