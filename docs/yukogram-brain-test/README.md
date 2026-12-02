# Проверка модуля связи с «мозгом» без сборки клиента

`Telegram/SourceFiles/yukogram/yukogram_brain.cpp` зависит только от Qt, поэтому его можно проверить отдельно от
всего клиента (Linux, Qt 5.15: `apt install qtbase5-dev g++`). `mock_brain.py` повторяет протокол настоящего
мозга из `app/yukogram/server.py` (проверка `Host`, токен на странице, `X-Token`), `test.cpp` гоняет по нему
проверку связи, получение токена со страницы, варианты ответа, перезапуск мозга (новый токен), неверный токен,
занятый чат, бота, выключенный мозг и чужой адрес.

```bash
g++ -std=c++17 -fPIC -DYUKOGRAM_STANDALONE_CHECK -I Telegram/SourceFiles $(pkg-config --cflags Qt5Core Qt5Network) \
  docs/yukogram-brain-test/test.cpp Telegram/SourceFiles/yukogram/yukogram_brain.cpp -o /tmp/brain_test \
  $(pkg-config --libs Qt5Core Qt5Network)
python3 docs/yukogram-brain-test/mock_brain.py 18765 &
/tmp/brain_test 18765    # в конце должно быть «ALL OK»
```
