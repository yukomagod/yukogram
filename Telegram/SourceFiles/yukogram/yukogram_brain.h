// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include <QtCore/QObject>
#include <QtCore/QString>
#include <QtCore/QStringList>

#include <QtCore/QJsonObject>

#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <vector>

class QNetworkAccessManager;
class QNetworkReply;

namespace Yukogram {

// The width of the windows of Yukogram: the default 320 px is too narrow
// for the buttons and the texts (the window of the client cuts it to fit).
inline constexpr auto kBoxWidth = 720;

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
	// The id of the request the brain keeps ("what did the AI see").
	QString promptId;
};

struct CheckResult {
	bool ok = false;
	QString text;
};

// The tones of an answer the brain knows (own ones included).
struct Tone {
	QString id;
	QString emoji;
	QString name;
};

struct TonesResult {
	bool ok = false;
	QString error;
	std::vector<Tone> tones;
};

// An answer of the brain to a request that has no fixed shape: its JSON.
// An auto-answer the brain is going to send after a pause.
struct PendingJob {
	QString id;
	QStringList messages;
	QString why;
	// Seconds since the epoch, as the brain counts them.
	double sendAt = 0.;
	bool manual = false;
};

struct ApiResult {
	bool ok = false;
	QString error;
	QJsonObject object;
};

// How the brain works in one chat: "off", "suggest" (variants on request and
// by themselves) or "auto" (answers on its own and calls the user when the
// talk is about money, meetings or anything serious).
struct ChatConfig {
	bool ok = false;
	QString error;
	QString mode = QStringLiteral("off");
	QString tone = QStringLiteral("me");
	QString name;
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

	// Any other request to the brain. A long one (a summary, a card built by
	// the AI) takes minutes: seconds is the time to wait for the answer.
	void get(
		const QString &path,
		std::function<void(ApiResult)> done,
		int seconds = 10);
	void post(
		const QString &path,
		const QJsonObject &body,
		std::function<void(ApiResult)> done,
		int seconds = 10);
	// A file to the brain (an export of a chat to learn from): the bytes go
	// as the body, the name in X-Filename.
	void upload(
		const QString &path,
		const QString &filename,
		std::shared_ptr<QByteArray> bytes,
		std::function<void(ApiResult)> done,
		int seconds = 900);
	// A file from the brain (the backup): the answer is not JSON.
	void download(
		const QString &path,
		std::function<void(bool ok, QString error, QByteArray data)> done,
		int seconds = 900);
	[[nodiscard]] static QString ApiPath(
		const QString &prefix,
		const QString &id,
		const QString &suffix = QString());

	void tones(std::function<void(TonesResult)> done);
	void chat(const QString &chatId, std::function<void(ChatConfig)> done);
	void setChat(
		const QString &chatId,
		const QString &mode,
		const QString &tone,
		std::function<void(ChatConfig)> done);

	// The stream of the brain's events (alerts, new variants of an answer,
	// results of the checks...): every event of the brain is a JSON object
	// with "type". Reconnects by itself, quietly, while the brain is not there.
	void subscribe(std::function<void(QJsonObject)> handler);

	// Variants the brain has prepared for a chat, by itself or on request,
	// that nobody has taken yet.
	[[nodiscard]] std::optional<Suggestion> ready(const QString &chatId) const;
	void clearReady(const QString &chatId);

	// The answer of a chat that waits for its time to be sent.
	[[nodiscard]] std::optional<PendingJob> pendingJob(
		const QString &chatId) const;
	void clearPending(const QString &chatId);
	// action: "cancel" or "now".
	void jobAction(
		const QString &jobId,
		const QString &action,
		std::function<void(ApiResult)> done);

	// For the tests of the module.
	[[nodiscard]] static std::vector<QJsonObject> ParseEvents(
		QByteArray &buffer,
		const QByteArray &chunk);
	[[nodiscard]] static QString ParseToken(const QByteArray &page);
	[[nodiscard]] static Suggestion ParseSuggestion(const QByteArray &body);
	[[nodiscard]] static QString LoopbackError(const QString &address);
	[[nodiscard]] static TonesResult ParseTones(const QByteArray &body);
	[[nodiscard]] static ChatConfig ParseChat(const QByteArray &body);
	[[nodiscard]] static ApiResult ParseApi(const QByteArray &body);

private:
	Brain();

	void load();
	void persist() const;
	[[nodiscard]] QString filePath() const;

	void withToken(
		const BrainSettings &settings,
		bool refresh,
		std::function<void(QString token, QString error)> done);
	// status is 0 and problem is set when the brain could not be reached or
	// let in; otherwise the answer of the brain is in data.
	void call(
		const BrainSettings &settings,
		bool post,
		const QString &path,
		const QJsonObject &body,
		bool retryOnForbidden,
		std::function<void(int status, QString problem, QByteArray data)> done,
		int timeoutSeconds = 0,
		std::shared_ptr<QByteArray> raw = nullptr,
		QString rawName = QString());
	void startStream();
	void scheduleStream();
	void handleEvent(const QJsonObject &event);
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
	std::vector<std::function<void(QJsonObject)>> _handlers;
	std::map<QString, Suggestion> _ready;
	std::map<QString, PendingJob> _jobs;
	QNetworkReply *_stream = nullptr;
	QByteArray _streamBuffer;
	int _streamRetry = 2000;
	bool _streamWaiting = false;
	bool _streamScheduled = false;

};

} // namespace Yukogram
