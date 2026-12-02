#include "yukogram/yukogram_brain.h"
#include <QtCore/QCoreApplication>
#include <QtCore/QTimer>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <cstdio>
#include <cstdlib>
using namespace Yukogram;
static int fails = 0;
#define EXPECT(c) do { if (!(c)) { std::printf("FAIL line %d: %s\n", __LINE__, #c); ++fails; } } while (0)
int main(int argc, char **argv) {
	QCoreApplication app(argc, argv);
	// pure functions
	EXPECT(Brain::ParseToken("<script>window.DV_TOKEN = \"abc_-123\";</script>") == "abc_-123");
	EXPECT(Brain::ParseToken("nothing").isEmpty());
	EXPECT(Brain::LoopbackError("http://127.0.0.1:8765").isEmpty());
	EXPECT(Brain::LoopbackError("http://localhost:8765/").isEmpty());
	EXPECT(!Brain::LoopbackError("http://example.com:8765").isEmpty());
	EXPECT(!Brain::LoopbackError("https://127.0.0.1:8765").isEmpty());
	EXPECT(!Brain::LoopbackError("garbage").isEmpty());
	EXPECT(!Brain::ParseSuggestion("not json").ok);
	EXPECT(Brain::ParseSuggestion("{\"error\":\"boom\"}").error == "boom");
	const auto good = Brain::ParseSuggestion(R"({"live":{"suggest":{"variants":[{"messages":["a","b"]},{"messages":[]},{"messages":["c"]}],"needs_you":true,"reason":"деньги"}}})");
	EXPECT(good.ok && good.variants.size() == 2 && good.variants[0].size() == 2 && good.needsYou && good.reason == "деньги");

	const auto port = QString::fromLatin1(argv[1]);
	auto &brain = Brain::Instance();
	auto observed = 0;
	brain.setObserver([&] { ++observed; });
	auto settings = BrainSettings();
	settings.address = "http://127.0.0.1:" + port;
	brain.saveSettings(settings);
	auto step = 0;
	auto next = std::function<void()>();
	auto http = new QNetworkAccessManager(&app);
	auto get = [&](const QString &path, std::function<void()> then) {
		auto r = http->get(QNetworkRequest(QUrl(settings.address + path)));
		QObject::connect(r, &QNetworkReply::finished, [r, then] { r->deleteLater(); then(); });
	};
	next = [&] {
		switch (step++) {
		case 0: brain.check(settings, [&](CheckResult c) { std::printf("check: %d %s\n", c.ok, qPrintable(c.text)); EXPECT(c.ok); next(); }); break;
		case 1: brain.suggest("-1001234567890", "коротко", [&](Suggestion s) {
			std::printf("suggest: ok=%d err=%s variants=%zu reason=%s\n", s.ok, qPrintable(s.error), s.variants.size(), qPrintable(s.reason));
			EXPECT(s.ok && s.variants.size() == 2 && s.variants[0].join("|") == "привет!|как дела?" && s.reason.contains("chat=-1001234567890") && s.reason.contains("hint=коротко")); next(); }); break;
		case 2: get("/__rotate", next); break; // the brain restarted: the old page token is stale
		case 3: brain.suggest("42", "", [&](Suggestion s) { std::printf("after restart: ok=%d err=%s\n", s.ok, qPrintable(s.error)); EXPECT(s.ok); next(); }); break;
		case 4: brain.suggest("5", "", [&](Suggestion s) { std::printf("bot chat: %s\n", qPrintable(s.error)); EXPECT(!s.ok && s.error.contains("бот")); next(); }); break;
		case 5: { auto bad = settings; bad.token = "wrong"; brain.saveSettings(bad);
			brain.suggest("42", "", [&](Suggestion s) { std::printf("wrong token: %s\n", qPrintable(s.error)); EXPECT(!s.ok && s.error.contains("токен")); brain.saveSettings(settings); next(); }); } break;
		case 6: get("/__busy", next); break;
		case 7: brain.suggest("42", "", [&](Suggestion s) { std::printf("busy: %s\n", qPrintable(s.error)); EXPECT(!s.ok && s.error.contains("думает")); next(); }); break;
		case 8: { auto off = settings; off.address = "http://127.0.0.1:1"; brain.check(off, [&](CheckResult c) { std::printf("not running: %s\n", qPrintable(c.text)); EXPECT(!c.ok && c.text.contains("не запущен")); next(); }); } break;
		case 9: { auto remote = settings; remote.address = "http://example.com"; brain.saveSettings(remote); brain.suggest("1", "", [&](Suggestion s) { EXPECT(!s.ok && s.error.contains("этом же компьютере")); brain.saveSettings(settings); next(); }); } break;
		default: EXPECT(observed >= 4); std::printf(fails ? "FAILED: %d\n" : "ALL OK\n", fails); app.exit(fails ? 1 : 0);
		}
	};
	QTimer::singleShot(0, next);
	QTimer::singleShot(30000, [&] { std::printf("TIMEOUT\n"); app.exit(2); });
	return app.exec();
}
