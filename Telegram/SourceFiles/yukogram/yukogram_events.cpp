// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_events.h"

#include "core/application.h"
#include "data/data_peer.h"
#include "data/data_session.h"
#include "main/main_session.h"
#include "rpl/event_stream.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_brain.h"
#include "yukogram/yukogram_chat.h"

#include <QtCore/QJsonObject>

namespace Yukogram {
namespace {

constexpr auto kDedupe = 5 * crl::time(1000);

[[nodiscard]] rpl::event_stream<QString> &ReadyStream() {
	static auto stream = rpl::event_stream<QString>();
	return stream;
}

void ShowAlert(const QString &text, crl::time duration) {
	static auto last = QString();
	static auto lastAt = crl::time(0);
	const auto now = crl::now();
	if (text == last && now - lastAt < kDedupe) {
		return; // The brain tells the same thing twice: once is enough.
	}
	last = text;
	lastAt = now;

	const auto window = Core::App().activeWindow();
	const auto controller = window ? window->sessionController() : nullptr;
	if (controller) {
		controller->showToast(text, duration);
	}
}

[[nodiscard]] QString ChatTitle(const QString &chatId) {
	const auto window = Core::App().activeWindow();
	const auto controller = window ? window->sessionController() : nullptr;
	const auto peerId = PeerFromBrainChatId(chatId);
	if (!controller || !peerId) {
		return QString();
	}
	return controller->session().data().peer(peerId)->name();
}

void Handle(const QJsonObject &event) {
	const auto type = event.value(QStringLiteral("type")).toString();
	const auto chatId = event.value(QStringLiteral("chat_id"))
		.toVariant().toString();
	if (type == QStringLiteral("live") || type == QStringLiteral("job_done")) {
		ReadyStream().fire_copy(chatId);
	} else if (type == QStringLiteral("notify")) {
		const auto level = event.value(QStringLiteral("level")).toString();
		const auto body = event.value(QStringLiteral("body")).toString();
		if (body.isEmpty()
			|| (level != QStringLiteral("warn")
				&& level != QStringLiteral("danger")
				&& level != QStringLiteral("alert"))) {
			return; // Everyday notes stay in the window of the brain.
		}
		const auto title = event.value(QStringLiteral("title")).toString();
		const auto mark = (level == QStringLiteral("warn"))
			? QString::fromUtf8("⚠ ")
			: QString::fromUtf8("⛔ ");
		ShowAlert(
			mark + (title.isEmpty() ? body : title + QLatin1Char('\n') + body),
			(level == QStringLiteral("warn")) ? 9000 : 15000);
	} else if (type == QStringLiteral("filecheck")) {
		const auto badge = event.value(QStringLiteral("badge")).toObject();
		if (badge.value(QStringLiteral("status")).toString()
			!= QStringLiteral("danger")) {
			return;
		}
		const auto what = badge.value(QStringLiteral("title")).toString();
		const auto title = ChatTitle(chatId);
		ShowAlert(
			QString::fromUtf8("⛔ Опасный файл")
				+ (title.isEmpty() ? QString() : QString::fromUtf8(" в чате «") + title + QString::fromUtf8("»"))
				+ (what.isEmpty() ? QString() : QString::fromUtf8(": ") + what),
			15000);
	}
}

} // namespace

void StartEvents() {
	static const auto started = [] {
		Brain::Instance().subscribe([](QJsonObject event) {
			Handle(event);
		});
		return true;
	}();
	Q_UNUSED(started);
}

rpl::producer<QString> ReadyChanges() {
	return ReadyStream().events();
}

} // namespace Yukogram
