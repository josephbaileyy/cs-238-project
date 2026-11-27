FROM cs238n/qutebrowser-e70f5b03
RUN rm -rf /usr/local/lib/python3.10/dist-packages/PyQt6/Qt6 /usr/local/lib/python3.10/dist-packages/PyQt6_Qt6* /usr/local/lib/python3.10/dist-packages/PyQt6_WebEngine_Qt6*
