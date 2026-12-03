// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_brain.h"

#ifdef YUKOGRAM_STANDALONE_CHECK
#include <QtCore/QDir>
#define YUKOGRAM_WORKING_DIR (QDir::tempPath() + QStringLiteral("/"))
#else // YUKOGRAM_STANDALONE_CHECK
#include "settings.h"
#define YUKOGRAM_WORKING_DIR cWorkingDir()
#endif // YUKOGRAM_STANDALONE_CHECK

#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QRegularExpression>
#include <QtCore/QUrl>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>

namespace Yukogram {
namespace {

constexpr auto kPingTimeout = 5 * 1000;
constexpr auto kPageTimeout = 10 * 1000;
// The brain asks Claude: it can take a while.
constexpr auto kSuggestTimeout = 150 * 1000;

[[nodiscard]] QString BaseUrl(const QString &address) {
	auto result = address.trimmed();
	while (result.endsWith(QLatin1Char('/'))) {
		result.chop(1);
	}
	return result;
}

[[nodiscard]] QString NetworkText(
		QNetworkReply::NetworkError error,
		const QString &address) {
	switch (error) {
	case QNetworkReply::ConnectionRefusedError:
	case QNetworkReply::RemoteHostClosedError:
	case QNetworkReply::HostNotFoundError:
		return QStringLiteral(
			"Мозг Yukogram не запущен (нет ответа по адресу %1)."
		).arg(address);
	case QNetworkReply::TimeoutError:
	case QNetworkReply::OperationCanceledError:
		return QStringLiteral("Мозг Yukogram не ответил вовремя.");
	default:
		return QStringLiteral("Не удалось связаться с мозгом Yukogram.");
	}
}

[[nodiscard]] QNetworkRequest MakeRequest(
		const QString &url,
		int timeout,
		const QString &token = QString()) {
	auto request = QNetworkRequest(QUrl(url));
	request.setTransferTimeout(timeout);
	if (!token.isEmpty()) {
		request.setRawHeader("X-Token", token.toUtf8());
	}
	return request;
}

} // namespace

Brain &Brain::Instance() {
	// Lives until the process ends, like the network access manager inside.
	static auto *instance = new Brain();
	return *instance;
}

Brain::Brain()
: _network(new QNetworkAccessManager(this)) {
	load();
}

QString Brain::filePath() const {
	return YUKOGRAM_WORKING_DIR + QStringLiteral("tdata/yukogram.json");
}

void Brain::load() {
	auto file = QFile(filePath());
	if (!file.open(QIODevice::ReadOnly)) {
		return;
	}
	const auto document = QJsonDocument::fromJson(file.readAll());
	if (!document.isObject()) {
		return;
	}
	const auto object = document.object();
	_settings.enabled = object.value(QStringLiteral("enabled")).toBool(true);
	const auto address = object.value(QStringLiteral("address")).toString();
	if (!address.trimmed().isEmpty()) {
		_settings.address = address.trimmed();
	}
	_settings.token = object.value(QStringLiteral("token")).toString().trimmed();
}

void Brain::persist() const {
	QDir().mkpath(YUKOGRAM_WORKING_DIR + QStringLiteral("tdata"));
	auto file = QFile(filePath());
	if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
		return;
	}
	auto object = QJsonObject();
	object.insert(QStringLiteral("enabled"), _settings.enabled);
	object.insert(QStringLiteral("address"), _settings.address);
	object.insert(QStringLiteral("token"), _settings.token);
	file.write(QJsonDocument(object).toJson(QJsonDocument::Indented));
}

BrainSettings Brain::settings() const {
	return _settings;
}

void Brain::saveSettings(const BrainSettings &settings) {
	_settings = settings;
	_settings.address = settings.address.trimmed();
	_settings.token = settings.token.trimmed();
	_pageToken = QString();
	persist();
	if (_observer) {
		_observer();
	}
}

void Brain::setObserver(std::function<void()> observer) {
	_observer = std::move(observer);
}

QString Brain::LoopbackError(const QString &address) {
	const auto url = QUrl(BaseUrl(address));
	if (!url.isValid()
		|| url.scheme() != QStringLiteral("http")
		|| url.host().isEmpty()) {
		return QStringLiteral(
			"Адрес должен быть такого вида: http://127.0.0.1:8765");
	}
	const auto host = url.host().toLower();
	if (host != QStringLiteral("127.0.0.1")
		&& host != QStringLiteral("localhost")
		&& host != QStringLiteral("::1")) {
		return QStringLiteral(
			"Мозг Yukogram должен работать на этом же компьютере: "
			"нужен адрес 127.0.0.1 или localhost.");
	}
	return QString();
}

QString Brain::ParseToken(const QByteArray &page) {
	static const auto expression = QRegularExpression(
		QStringLiteral("DV_TOKEN\\s*=\\s*\"([^\"]+)\""));
	const auto match = expression.match(QString::fromUtf8(page));
	return match.hasMatch() ? match.captured(1) : QString();
}

Suggestion Brain::ParseSuggestion(const QByteArray &body) {
	auto result = Suggestion();
	const auto document = QJsonDocument::fromJson(body);
	if (!document.isObject()) {
		result.error = QStringLiteral("Мозг Yukogram ответил непонятно.");
		return result;
	}
	const auto root = document.object();
	const auto error = root.value(QStringLiteral("error")).toString();
	if (!error.isEmpty()) {
		result.error = error;
		return result;
	}
	const auto live = root.value(QStringLiteral("live")).toObject();
	if (live.value(QStringLiteral("busy")).toBool()) {
		result.error = QStringLiteral(
			"Мозг ещё думает над этим чатом. Подожди немного.");
		return result;
	}
	const auto liveError = live.value(QStringLiteral("error")).toString();
	if (!liveError.isEmpty()) {
		result.error = liveError;
		return result;
	}
	const auto suggest = live.value(QStringLiteral("suggest")).toObject();
	const auto variants = suggest.value(QStringLiteral("variants")).toArray();
	for (const auto &value : variants) {
		auto messages = QStringList();
		const auto list = value.toObject()
			.value(QStringLiteral("messages")).toArray();
		for (const auto &message : list) {
			const auto text = message.toString().trimmed();
			if (!text.isEmpty()) {
				messages.push_back(text);
			}
		}
		if (!messages.isEmpty()) {
			result.variants.push_back(messages);
		}
	}
	result.needsYou = suggest.value(QStringLiteral("needs_you")).toBool();
	result.reason = suggest.value(QStringLiteral("reason")).toString();
	if (result.variants.empty()) {
		result.error = QStringLiteral(
			"Мозг не предложил ни одного варианта ответа.");
		return result;
	}
	result.ok = true;
	return result;
}

void Brain::withToken(
		const BrainSettings &settings,
		bool refresh,
		std::function<void(QString token, QString error)> done) {
	if (!settings.token.isEmpty()) {
		done(settings.token, QString());
		return;
	}
	if (!refresh && !_pageToken.isEmpty()) {
		done(_pageToken, QString());
		return;
	}
	const auto base = BaseUrl(settings.address);
	const auto reply = _network->get(MakeRequest(base + QStringLiteral("/"), kPageTimeout));
	connect(reply, &QNetworkReply::finished, this, [=] {
		const auto error = reply->error();
		const auto data = reply->readAll();
		reply->deleteLater();
		if (error != QNetworkReply::NoError) {
			done(QString(), NetworkText(error, base));
			return;
		}
		const auto token = ParseToken(data);
		if (token.isEmpty()) {
			done(QString(), QStringLiteral(
				"Не удалось получить токен со страницы мозга Yukogram."));
			return;
		}
		_pageToken = token;
		done(token, QString());
	});
}

void Brain::check(
		const BrainSettings &settings,
		std::function<void(CheckResult)> done) {
	const auto problem = LoopbackError(settings.address);
	if (!problem.isEmpty()) {
		done({ false, problem });
		return;
	}
	const auto base = BaseUrl(settings.address);
	const auto reply = _network->get(MakeRequest(base + QStringLiteral("/ping"), kPingTimeout));
	connect(reply, &QNetworkReply::finished, this, [=] {
		const auto error = reply->error();
		const auto text = QString::fromUtf8(reply->readAll()).trimmed();
		reply->deleteLater();
		if (error != QNetworkReply::NoError) {
			done({ false, NetworkText(error, base) });
			return;
		}
		if (!text.startsWith(QStringLiteral("yukogram"))) {
			done({ false, QStringLiteral("По этому адресу отвечает не Yukogram.") });
			return;
		}
		withToken(settings, true, [=](QString token, QString tokenError) {
			if (!tokenError.isEmpty()) {
				done({ false, tokenError });
				return;
			}
			const auto state = _network->get(MakeRequest(
				base + QStringLiteral("/api/state"),
				kPageTimeout,
				token));
			connect(state, &QNetworkReply::finished, this, [=] {
				const auto status = state->attribute(
					QNetworkRequest::HttpStatusCodeAttribute).toInt();
				const auto error = state->error();
				state->deleteLater();
				if (status == 403) {
					done({ false, QStringLiteral(
						"Нет доступа: неверный токен.") });
				} else if (error != QNetworkReply::NoError) {
					done({ false, NetworkText(error, base) });
				} else {
					done({ true, QStringLiteral("Связь есть: %1.").arg(text) });
				}
			});
		});
	});
}

void Brain::postSuggest(
		const BrainSettings &settings,
		const QString &chatId,
		const QString &hint,
		bool retryOnForbidden,
		std::function<void(Suggestion)> done) {
	const auto fail = [=](const QString &text) {
		auto result = Suggestion();
		result.error = text;
		done(std::move(result));
	};
	withToken(settings, false, [=](QString token, QString tokenError) {
		if (!tokenError.isEmpty()) {
			fail(tokenError);
			return;
		}
		const auto base = BaseUrl(settings.address);
		auto request = MakeRequest(
			base
				+ QStringLiteral("/api/chats/")
				+ QString::fromLatin1(QUrl::toPercentEncoding(chatId))
				+ QStringLiteral("/suggest"),
			kSuggestTimeout,
			token);
		request.setHeader(
			QNetworkRequest::ContentTypeHeader,
			QStringLiteral("application/json"));
		auto body = QJsonObject();
		body.insert(QStringLiteral("hint"), hint);
		const auto reply = _network->post(
			request,
			QJsonDocument(body).toJson(QJsonDocument::Compact));
		connect(reply, &QNetworkReply::finished, this, [=] {
			const auto status = reply->attribute(
				QNetworkRequest::HttpStatusCodeAttribute).toInt();
			const auto error = reply->error();
			const auto data = reply->readAll();
			reply->deleteLater();
			if (status == 403) {
				// The page token is new with every start of the brain.
				if (retryOnForbidden && settings.token.isEmpty()) {
					_pageToken = QString();
					postSuggest(settings, chatId, hint, false, done);
				} else {
					fail(QStringLiteral(
						"Нет доступа: неверный токен. "
						"Проверь настройки Yukogram."));
				}
				return;
			}
			if (status == 0 && error != QNetworkReply::NoError) {
				fail(NetworkText(error, base));
				return;
			}
			done(ParseSuggestion(data));
		});
	});
}

void Brain::call(
		const BrainSettings &settings,
		bool post,
		const QString &path,
		const QJsonObject &body,
		bool retryOnForbidden,
		std::function<void(int status, QString problem, QByteArray data)> done) {
	withToken(settings, false, [=](QString token, QString tokenError) {
		if (!tokenError.isEmpty()) {
			done(0, tokenError, QByteArray());
			return;
		}
		const auto base = BaseUrl(settings.address);
		auto request = MakeRequest(base + path, kPageTimeout, token);
		QNetworkReply *reply = nullptr;
		if (post) {
			request.setHeader(
				QNetworkRequest::ContentTypeHeader,
				QStringLiteral("application/json"));
			reply = _network->post(
				request,
				QJsonDocument(body).toJson(QJsonDocument::Compact));
		} else {
			reply = _network->get(request);
		}
		connect(reply, &QNetworkReply::finished, this, [=] {
			const auto status = reply->attribute(
				QNetworkRequest::HttpStatusCodeAttribute).toInt();
			const auto error = reply->error();
			const auto data = reply->readAll();
			reply->deleteLater();
			if (status == 403) {
				// The page token is new with every start of the brain.
				if (retryOnForbidden && settings.token.isEmpty()) {
					_pageToken = QString();
					call(settings, post, path, body, false, done);
				} else {
					done(0, QStringLiteral(
						"Нет доступа: неверный токен. "
						"Проверь настройки Yukogram."), data);
				}
				return;
			}
			if (status == 0 && error != QNetworkReply::NoError) {
				done(0, NetworkText(error, base), data);
				return;
			}
			done(status, QString(), data);
		});
	});
}

TonesResult Brain::ParseTones(const QByteArray &body) {
	auto result = TonesResult();
	const auto document = QJsonDocument::fromJson(body);
	if (!document.isObject()) {
		result.error = QStringLiteral("Мозг Yukogram ответил непонятно.");
		return result;
	}
	const auto root = document.object();
	const auto error = root.value(QStringLiteral("error")).toString();
	if (!error.isEmpty()) {
		result.error = error;
		return result;
	}
	const auto list = root.value(QStringLiteral("tones")).toArray();
	for (const auto &value : list) {
		const auto object = value.toObject();
		auto tone = Tone{
			object.value(QStringLiteral("id")).toString(),
			object.value(QStringLiteral("emoji")).toString(),
			object.value(QStringLiteral("name")).toString(),
		};
		if (!tone.id.isEmpty()) {
			if (tone.name.isEmpty()) {
				tone.name = tone.id;
			}
			result.tones.push_back(std::move(tone));
		}
	}
	if (result.tones.empty()) {
		result.error = QStringLiteral("У мозга нет ни одного тона ответа.");
		return result;
	}
	result.ok = true;
	return result;
}

ChatConfig Brain::ParseChat(const QByteArray &body) {
	auto result = ChatConfig();
	const auto document = QJsonDocument::fromJson(body);
	if (!document.isObject()) {
		result.error = QStringLiteral("Мозг Yukogram ответил непонятно.");
		return result;
	}
	const auto root = document.object();
	const auto error = root.value(QStringLiteral("error")).toString();
	if (!error.isEmpty()) {
		result.error = error;
		return result;
	}
	const auto chat = root.value(QStringLiteral("chat")).toObject();
	const auto mode = chat.value(QStringLiteral("mode")).toString();
	if (mode.isEmpty()) {
		result.error = QStringLiteral("Мозг не сказал, как он работает в этом чате.");
		return result;
	}
	result.mode = mode;
	result.tone = chat.value(QStringLiteral("tone")).toString(
		QStringLiteral("me"));
	result.name = chat.value(QStringLiteral("name")).toString();
	result.ok = true;
	return result;
}

void Brain::tones(std::function<void(TonesResult)> done) {
	const auto settings = _settings;
	const auto problem = LoopbackError(settings.address);
	if (!problem.isEmpty()) {
		auto result = TonesResult();
		result.error = problem;
		done(std::move(result));
		return;
	}
	call(settings, false, QStringLiteral("/api/state"), QJsonObject(), true, [=](int, QString failed, QByteArray data) {
		if (!failed.isEmpty()) {
			auto result = TonesResult();
			result.error = failed;
			done(std::move(result));
			return;
		}
		done(ParseTones(data));
	});
}

void Brain::chat(
		const QString &chatId,
		std::function<void(ChatConfig)> done) {
	const auto settings = _settings;
	const auto problem = LoopbackError(settings.address);
	if (!problem.isEmpty()) {
		auto result = ChatConfig();
		result.error = problem;
		done(std::move(result));
		return;
	}
	const auto path = QStringLiteral("/api/chats/")
		+ QString::fromLatin1(QUrl::toPercentEncoding(chatId));
	call(settings, false, path, QJsonObject(), true, [=](int, QString failed, QByteArray data) {
		if (!failed.isEmpty()) {
			auto result = ChatConfig();
			result.error = failed;
			done(std::move(result));
			return;
		}
		done(ParseChat(data));
	});
}

void Brain::setChat(
		const QString &chatId,
		const QString &mode,
		const QString &tone,
		std::function<void(ChatConfig)> done) {
	const auto settings = _settings;
	const auto problem = LoopbackError(settings.address);
	if (!problem.isEmpty()) {
		auto result = ChatConfig();
		result.error = problem;
		done(std::move(result));
		return;
	}
	const auto path = QStringLiteral("/api/chats/")
		+ QString::fromLatin1(QUrl::toPercentEncoding(chatId))
		+ QStringLiteral("/config");
	auto body = QJsonObject();
	body.insert(QStringLiteral("mode"), mode);
	body.insert(QStringLiteral("tone"), tone);
	call(settings, true, path, body, true, [=](int, QString failed, QByteArray data) {
		if (!failed.isEmpty()) {
			auto result = ChatConfig();
			result.error = failed;
			done(std::move(result));
			return;
		}
		done(ParseChat(data));
	});
}

void Brain::suggest(
		const QString &chatId,
		const QString &hint,
		std::function<void(Suggestion)> done) {
	const auto settings = _settings;
	const auto problem = LoopbackError(settings.address);
	if (!problem.isEmpty()) {
		auto result = Suggestion();
		result.error = problem;
		done(std::move(result));
		return;
	}
	postSuggest(settings, chatId, hint, true, std::move(done));
}

} // namespace Yukogram
