#include "yukogram/yukogram_brain.h"
#include <QtCore/QCoreApplication>
#include <QtCore/QTimer>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonObject>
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
		case 8: brain.tones([&](TonesResult r) { std::printf("tones: ok=%d n=%zu first=%s\n", r.ok, r.tones.size(), r.tones.empty() ? "" : qPrintable(r.tones[0].name)); EXPECT(r.ok && r.tones.size() == 3 && r.tones[1].id == "short" && r.tones[2].name == "С юмором"); next(); }); break;
		case 9: brain.chat("-1001234567890", [&](ChatConfig c) { std::printf("chat: mode=%s tone=%s name=%s\n", qPrintable(c.mode), qPrintable(c.tone), qPrintable(c.name)); EXPECT(c.ok && c.mode == "off" && c.tone == "me" && c.name.contains("1001234567890")); next(); }); break;
		case 10: brain.setChat("42", "auto", "fun", [&](ChatConfig c) { EXPECT(c.ok && c.mode == "auto" && c.tone == "fun"); brain.chat("42", [&](ChatConfig again) { std::printf("saved: mode=%s tone=%s\n", qPrintable(again.mode), qPrintable(again.tone)); EXPECT(again.ok && again.mode == "auto" && again.tone == "fun"); next(); }); }); break;
		case 11: brain.setChat("5", "auto", "me", [&](ChatConfig c) { std::printf("bot mode: %s\n", qPrintable(c.error)); EXPECT(!c.ok && c.error.contains("бот")); next(); }); break;
		case 12: get("/__rotate", next); break;
		case 13: brain.chat("42", [&](ChatConfig c) { std::printf("chat after restart: ok=%d\n", c.ok); EXPECT(c.ok && c.mode == "auto"); next(); }); break;
		case 14: {
			auto states = std::make_shared<int>(0), notifies = std::make_shared<int>(0), lives = std::make_shared<int>(0);
			brain.subscribe([=](QJsonObject e) {
				const auto type = e.value("type").toString();
				if (type == "state") ++*states; else if (type == "notify") ++*notifies; else if (type == "live") ++*lives;
			});
			QTimer::singleShot(6500, [&, states, notifies, lives] {
				std::printf("events: state=%d notify=%d live=%d\n", *states, *notifies, *lives);
				EXPECT(*states >= 2 && *notifies >= 2 && *lives >= 4); // came back after the end of the stream
				const auto ready = brain.ready("42");
				EXPECT(ready && ready->ok && ready->variants.size() == 1 && ready->variants[0].join("|") == "ок");
				EXPECT(!brain.ready("7")); // the brain is busy there: nothing is ready
				brain.clearReady("42"); EXPECT(!brain.ready("42"));
				next();
			});
		} break;
		case 15: brain.get("/api/promises", [&](ApiResult r) { const auto open = r.object.value("open").toArray(); std::printf("promises: ok=%d n=%d first=%s\n", r.ok, int(open.size()), qPrintable(open.isEmpty() ? QString() : open[0].toObject().value("text").toString())); EXPECT(r.ok && open.size() == 1 && open[0].toObject().value("text").toString() == "позвонить"); next(); }); break;
		case 16: brain.get(Brain::ApiPath("/api/people/", "42"), [&](ApiResult r) { std::printf("person: %s\n", qPrintable(r.object.value("card").toString())); EXPECT(r.ok && r.object.value("card").toString() == "Любит шутки" && r.object.value("count").toInt() == 120); next(); }, 5); break;
		case 17: { QJsonObject b; b.insert("x", 1); brain.post(Brain::ApiPath("/api/chats/", "-1001", "/summary"), b, [&](ApiResult r) { std::printf("summary: %s\n", qPrintable(r.object.value("text").toString())); EXPECT(r.ok && r.object.value("text").toString().contains("встретиться")); next(); }, 120); } break;
		case 18: { QJsonObject b; b.insert("paused", true); brain.post("/api/pause", b, [&](ApiResult r) { EXPECT(r.ok && r.object.value("settings").toObject().value("paused").toBool()); next(); }); } break;
		case 19: brain.post(Brain::ApiPath("/api/people/", "42", "/card/build"), QJsonObject(), [&](ApiResult r) { std::printf("card build: %s\n", qPrintable(r.error)); EXPECT(!r.ok && r.error.contains("переписки")); next(); }); break;
		case 20: { auto off = settings; off.address = "http://127.0.0.1:1"; brain.check(off, [&](CheckResult c) { std::printf("not running: %s\n", qPrintable(c.text)); EXPECT(!c.ok && c.text.contains("не запущен")); next(); }); } break;
		case 21: { auto remote = settings; remote.address = "http://example.com"; brain.saveSettings(remote); brain.suggest("1", "", [&](Suggestion s) { EXPECT(!s.ok && s.error.contains("этом же компьютере")); brain.saveSettings(settings); next(); }); } break;
		default: EXPECT(observed >= 4); std::printf(fails ? "FAILED: %d\n" : "ALL OK\n", fails); app.exit(fails ? 1 : 0);
		}
	};
	QTimer::singleShot(0, next);
	QTimer::singleShot(30000, [&] { std::printf("TIMEOUT\n"); app.exit(2); });
	return app.exec();
}
