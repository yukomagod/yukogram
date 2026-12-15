// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_claude.h"

#include "lang/lang_keys.h"
#include "styles/style_layers.h"
#include "ui/layers/generic_box.h"
#include "ui/widgets/labels.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_brain.h"

#include <QtCore/QDateTime>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonObject>

namespace Yukogram {
namespace {

constexpr auto kLongRequest = 120;

[[nodiscard]] QString U(const char *text) {
	return QString::fromUtf8(text);
}

[[nodiscard]] QString Percent(double used) {
	return QString::number(int(used * 100. + 0.5)) + QStringLiteral("%");
}

[[nodiscard]] QString ResetText(double resets) {
	if (resets <= 0) {
		return QString();
	}
	const auto at = QDateTime::fromSecsSinceEpoch(qint64(resets));
	return U(", сброс ") + at.toString(QStringLiteral("dd.MM HH:mm"));
}

[[nodiscard]] QString ClaudeText(const QJsonObject &state) {
	auto lines = QStringList();
	const auto ai = state.value(QStringLiteral("ai")).toObject();
	const auto cc = ai.value(QStringLiteral("cc")).toObject();
	const auto provider = ai.value(QStringLiteral("provider")).toString();
	const auto model = ai.value(QStringLiteral("model")).toString();
	const auto ready = ai.value(QStringLiteral("ready")).toBool();
	lines.push_back(U("ИИ: %1, модель %2 — %3").arg(
		(provider == QStringLiteral("claude_code"))
			? U("подписка Claude")
			: (provider == QStringLiteral("anthropic"))
			? U("ключ Anthropic")
			: provider,
		model,
		ready ? U("на связи") : U("не готов")));
	if (provider == QStringLiteral("claude_code")) {
		if (!cc.value(QStringLiteral("found")).toBool()) {
			lines.push_back(U("Claude Code не установлен."));
		} else {
			const auto account = cc.value(QStringLiteral("account")).toString();
			const auto plan = cc.value(QStringLiteral("plan")).toString();
			lines.push_back(cc.value(QStringLiteral("logged_in")).toBool()
				? U("Вход выполнен") + (account.isEmpty()
					? QString()
					: U(": ") + account)
					+ (plan.isEmpty() ? QString() : U(", тариф ") + plan)
				: U("Вход в Claude не выполнен."));
		}
	}
	const auto down = ai.value(QStringLiteral("down")).toObject();
	if (!down.isEmpty()) {
		lines.push_back(U("Сейчас ИИ недоступен: ")
			+ down.value(QStringLiteral("text")).toString());
	}
	const auto limits = state.value(QStringLiteral("limits")).toObject();
	const auto kind = limits.value(QStringLiteral("kind")).toString();
	lines.push_back(QString());
	if (kind == QStringLiteral("subscription")) {
		lines.push_back(U("Лимиты подписки:"));
		const auto windows = limits.value(QStringLiteral("windows")).toArray();
		if (windows.isEmpty()) {
			lines.push_back(U("   данных пока нет, нажмите «Проверить сейчас»"));
		}
		for (const auto &value : windows) {
			const auto window = value.toObject();
			lines.push_back(U("   %1: использовано %2%3").arg(
				window.value(QStringLiteral("name")).toString(),
				Percent(window.value(QStringLiteral("used")).toDouble()),
				ResetText(window.value(QStringLiteral("resets")).toDouble())));
		}
		const auto status = limits.value(QStringLiteral("status")).toString();
		if (status == QStringLiteral("rejected")) {
			lines.push_back(U("Лимит исчерпан: Claude отвечает отказом до сброса."));
		}
	} else if (kind == QStringLiteral("api")) {
		lines.push_back(U("Ключ API: лимиты по минутам задаёт сервис."));
		for (const auto &value : limits.value(QStringLiteral("counters")).toArray()) {
			const auto counter = value.toObject();
			lines.push_back(U("   %1: осталось %2 из %3").arg(
				counter.value(QStringLiteral("name")).toString(),
				QString::number(counter.value(QStringLiteral("left")).toInt()),
				QString::number(counter.value(QStringLiteral("limit")).toInt())));
		}
	} else if (kind == QStringLiteral("local")) {
		lines.push_back(U("Локальная модель: лимитов нет."));
	}
	lines.push_back(U("Запросов мозга сегодня: %1 из %2").arg(
		QString::number(limits.value(QStringLiteral("calls_today")).toInt()),
		QString::number(limits.value(QStringLiteral("daily_max")).toInt())));
	const auto guard = limits.value(QStringLiteral("guard")).toObject();
	if (guard.value(QStringLiteral("on")).toBool()
		&& !guard.value(QStringLiteral("reason")).toString().isEmpty()) {
		lines.push_back(U("Страж лимита: ")
			+ guard.value(QStringLiteral("reason")).toString());
	}
	return lines.join(QLatin1Char('\n'));
}

void FillClaudeBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject state) {
	box->setTitle(rpl::single(U("Claude и лимиты")));
	box->setWidth(kBoxWidth);
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(ClaudeText(state)),
		st::boxLabel));
	const auto reopen = [=] {
		box->closeBox();
		ShowClaudeBox(controller);
	};
	box->addButton(rpl::single(U("Проверить сейчас")), [=] {
		controller->showToast(U("Спрашиваю у Claude…"));
		Brain::Instance().post(
			QStringLiteral("/api/limits/probe"),
			QJsonObject(),
			crl::guard(controller, [=](ApiResult result) {
				if (!result.ok) {
					controller->showToast(result.error);
					return;
				}
				reopen();
			}),
			kLongRequest);
	});
	box->addLeftButton(rpl::single(U("Проверить связь")), [=] {
		controller->showToast(U("Проверяю связь с ИИ…"));
		Brain::Instance().post(
			QStringLiteral("/api/ai/check"),
			QJsonObject(),
			crl::guard(controller, [=](ApiResult result) {
				controller->showToast(result.ok
					? U("ИИ отвечает.")
					: result.error);
			}),
			kLongRequest);
	});
	const auto cc = state.value(QStringLiteral("ai")).toObject()
		.value(QStringLiteral("cc")).toObject();
	const auto provider = state.value(QStringLiteral("ai")).toObject()
		.value(QStringLiteral("provider")).toString();
	if (provider == QStringLiteral("claude_code")) {
		const auto found = cc.value(QStringLiteral("found")).toBool();
		const auto loggedIn = cc.value(QStringLiteral("logged_in")).toBool();
		if (!found || !loggedIn) {
			const auto action = found
				? QStringLiteral("login")
				: QStringLiteral("install");
			box->addLeftButton(
				rpl::single(found ? U("Войти в Claude") : U("Установить Claude Code")),
				[=] {
					Brain::Instance().post(
						QStringLiteral("/api/ai/cc/") + action,
						QJsonObject(),
						crl::guard(controller, [=](ApiResult result) {
							controller->showToast(result.ok
								? U("Окно открыто: следуйте его подсказкам.")
								: result.error);
						}),
						kLongRequest);
				});
		}
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

} // namespace

void ShowClaudeBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/state"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillClaudeBox, controller, result.object));
		}));
}

} // namespace Yukogram
