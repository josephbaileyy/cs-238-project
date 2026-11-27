FROM cs238n/qutebrowser-c09e1439
# Remove the leftover x86 bundled-Qt folder from the PyPI wheels so Qt finds the system (arm64) plugins
RUN rm -rf /usr/local/lib/python3.9/site-packages/PyQt5/Qt5 /usr/local/lib/python3.9/site-packages/PyQt5_Qt5* /usr/local/lib/python3.9/site-packages/PyQtWebEngine_Qt5*
