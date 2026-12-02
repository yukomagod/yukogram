// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include <QtCore/QObject>
#include <QtCore/QString>
#include <QtCore/QStringList>

#include <functional>
#include <vector>

class QNetworkAccessManager;
class QNetworkReply;

namespace Yukogram {

// The client talks to the Yukogram "brain" (the Python program from the
// main branch) over HTTP on this computer, like the brain's own window does:
//   GET  /ping                          "yukogram <version>"
//   GET  /                              the page with window.DV_TOKEN = "..."
//   POST /api/chats/<id>/suggest        {"hint": "..."} -> {"live": {"suggest": {"variants": [{"messages": [...]}]}}}
// Every /api request carries the token in the X-Token header. Only loopback
// addresses are used: the token and the chat ids never leave this computer.

struct BrainSettings {
	bool enabled = true;
	QString address = QStringLiteral("http://127.0.0.1:8765");
	// Empty: taken from the brain's page on every start of the client.
	QString token;
};

struct Suggestion {
	bool ok = false;
	QString error;
	// Every variant is one or several messages, sent one after another.
	std::vector<QStringList> variants;
	bool needsYou = false;
	QString reason;
};

struct CheckResult {
	bool ok = false;
	QString text;
};

class Brain final : public QObject {
public:
	[[nodiscard]] static Brain &Instance();

	[[nodiscard]] BrainSettings settings() const;
	void saveSettings(const BrainSettings &settings);
	// Called after the settings were saved: the interface refreshes itself.
	void setObserver(std::function<void()> observer);

	// Tries the given (maybe not saved yet) settings: the brain answers and
	// lets this client in.
	void check(const BrainSettings &settings, std::function<void(CheckResult)> done);

	// chatId is the Telegram id of the chat as the brain writes it: the user
	// id, minus the group id, or -1000000000000 minus the channel id.
	void suggest(
		const QString &chatId,
		const QString &hint,
		std::function<void(Suggestion)> done);

	// For the tests of the module.
	[[nodiscard]] static QString ParseToken(const QByteArray &page);
	[[nodiscard]] static Suggestion ParseSuggestion(const QByteArray &body);
	[[nodiscard]] static QString LoopbackError(const QString &address);

private:
	Brain();

	void load();
	void persist() const;
	[[nodiscard]] QString filePath() const;

	void withToken(
		const BrainSettings &settings,
		bool refresh,
		std::function<void(QString token, QString error)> done);
	void postSuggest(
		const BrainSettings &settings,
		const QString &chatId,
		const QString &hint,
		bool retryOnForbidden,
		std::function<void(Suggestion)> done);

	QNetworkAccessManager *_network = nullptr;
	BrainSettings _settings;
	QString _pageToken;
	std::function<void()> _observer;

};

} // namespace Yukogram
