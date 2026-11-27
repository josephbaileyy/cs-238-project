FROM cs238n/qutebrowser-35168ade
RUN apt-get update && apt-get install -y python3-pyqt5.qtquick python3-pyqt5.qtsql python3-pyqt5.qtopengl python3-pyqt5.qtsvg && rm -rf /var/lib/apt/lists/* && python -c "import PyQt5.QtQml, PyQt5.QtSql, PyQt5.QtQuickWidgets, PyQt5.QtOpenGL, PyQt5.QtPrintSupport, PyQt5.QtTest; print('mods ok')"
