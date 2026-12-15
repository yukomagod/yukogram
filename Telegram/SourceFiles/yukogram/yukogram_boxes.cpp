// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_boxes.h"

#include "base/unique_qptr.h"
#include "lang/lang_keys.h"
#include "settings/settings_common.h"
#include "styles/style_layers.h"
#include "styles/style_settings.h"
#include "styles/style_widgets.h"
#include "ui/layers/generic_box.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/labels.h"
#include "ui/widgets/popup_menu.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_brain.h"
#include "yukogram/yukogram_chat.h"

#include <QtCore/QDateTime>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonObject>
#include <QtGui/QClipboard>
#include <QtGui/QGuiApplication>

namespace Yukogram {
namespace {

constexpr auto kLongRequest = 240; // seconds: the AI reads and writes
constexpr auto kHourMinutes = 60;
constexpr auto kDayMinutes = 24 * 60;

void FillTextBox(
		not_null<Ui::GenericBox*> box,
		QString title,
		QString text) {
	box->setTitle(rpl::single(title));
	box->setWidth(kBoxWidth);
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(text),
		st::boxLabel));
	box->addLeftButton(
		rpl::single(QString::fromUtf8("Копировать")),
		[=] { QGuiApplication::clipboard()->setText(text); });
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

void FillCardBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QString chatId,
		QString title,
		QString card,
		int messages,
		int mine) {
	box->setTitle(rpl::single(QString::fromUtf8("Собеседник: ") + title));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	Ui::AddSubsectionTitle(
		layout,
		rpl::single(QString::fromUtf8("Что Yukogram о нём знает")));
	layout->add(
		object_ptr<Ui::FlatLabel>(
			layout,
			rpl::single(QString::fromUtf8(
				"В переписке %1 сообщений, ваших из них %2. Карточка "
				"помогает писать ему так, как нужно именно этому человеку: "
				"её можно поправить руками или попросить ИИ написать заново."
			).arg(messages).arg(mine)),
			st::boxLabel),
		st::boxRowPadding);
	Ui::AddSkip(layout);
	const auto field = layout->add(
		object_ptr<Ui::InputField>(
			layout,
			st::defaultInputField,
			Ui::InputField::Mode::MultiLine,
			rpl::single(QString::fromUtf8("Карточка пока пустая")),
			card),
		st::boxRowPadding);

	const auto path = [=](const QString &suffix) {
		return Brain::ApiPath(QStringLiteral("/api/people/"), chatId, suffix);
	};
	box->addButton(tr::lng_settings_save(), [=] {
		auto body = QJsonObject();
		body.insert(QStringLiteral("text"), field->getLastText());
		Brain::Instance().post(
			path(QStringLiteral("/card")),
			body,
			crl::guard(box, [=](ApiResult result) {
				controller->showToast(result.ok
					? QString::fromUtf8("Карточка сохранена.")
					: result.error);
				if (result.ok) {
					box->closeBox();
				}
			}));
	});
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
	box->addLeftButton(
		rpl::single(QString::fromUtf8("Вернуть прежнюю")),
		[=] {
			Brain::Instance().post(
				path(QStringLiteral("/card/undo")),
				QJsonObject(),
				crl::guard(box, [=](ApiResult result) {
					if (!result.ok) {
						controller->showToast(result.error);
						return;
					}
					field->setText(result.object.value(
						QStringLiteral("card")).toString());
					controller->showToast(QString::fromUtf8(
						"Вернул прежнюю карточку. Сохраните, если нравится."));
				}));
		});
	box->addLeftButton(
		rpl::single(QString::fromUtf8("Написать заново (ИИ)")),
		[=] {
			controller->showToast(QString::fromUtf8(
				"ИИ читает переписку и пишет карточку, это может занять "
				"минуту…"));
			Brain::Instance().post(
				path(QStringLiteral("/card/build")),
				QJsonObject(),
				crl::guard(box, [=](ApiResult result) {
					if (!result.ok) {
						controller->showToast(result.error);
						return;
					}
					field->setText(result.object.value(
						QStringLiteral("card")).toString());
					controller->showToast(QString::fromUtf8(
						"Карточка написана. Сохраните, если нравится."));
				}),
				kLongRequest);
		});
}

void FillPromisesBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonArray items) {
	box->setTitle(rpl::single(QString::fromUtf8("Обещания и напоминания")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	if (items.isEmpty()) {
		layout->add(
			object_ptr<Ui::FlatLabel>(
				layout,
				rpl::single(QString::fromUtf8(
					"Открытых обещаний и напоминаний нет.")),
				st::boxLabel),
			st::boxRowPadding);
	}
	const auto menu = box->lifetime().make_state<
		base::unique_qptr<Ui::PopupMenu>>();
	for (const auto &value : items) {
		const auto item = value.toObject();
		const auto id = item.value(QStringLiteral("id")).toString();
		const auto chat = item.value(QStringLiteral("chat_name")).toString();
		const auto text = item.value(QStringLiteral("text")).toString();
		const auto due = qint64(item.value(QStringLiteral("due")).toDouble());
		const auto when = due
			? QDateTime::fromSecsSinceEpoch(due).toString(
				QStringLiteral("dd.MM HH:mm"))
			: QString();
		const auto button = Settings::AddButtonWithLabel(
			layout,
			rpl::single(chat.isEmpty() ? text : chat + QStringLiteral(": ") + text),
			rpl::single(when),
			st::settingsButtonNoIcon);
		button->setClickedCallback([=] {
			const auto act = [=](const QString &action, int minutes) {
				auto body = QJsonObject();
				body.insert(QStringLiteral("action"), action);
				body.insert(QStringLiteral("minutes"), minutes);
				Brain::Instance().post(
					Brain::ApiPath(QStringLiteral("/api/promises/"), id),
					body,
					crl::guard(box, [=](ApiResult result) {
						controller->showToast(result.ok
							? QString::fromUtf8("Готово.")
							: result.error);
						if (result.ok) {
							box->closeBox();
						}
					}));
			};
			*menu = base::make_unique_q<Ui::PopupMenu>(button.get());
			(*menu)->addAction(
				QString::fromUtf8("Выполнено"),
				[=] { act(QStringLiteral("done"), 0); });
			(*menu)->addAction(
				QString::fromUtf8("Напомнить через час"),
				[=] { act(QStringLiteral("snooze"), kHourMinutes); });
			(*menu)->addAction(
				QString::fromUtf8("Напомнить завтра"),
				[=] { act(QStringLiteral("snooze"), kDayMinutes); });
			(*menu)->addAction(
				QString::fromUtf8("Убрать"),
				[=] { act(QStringLiteral("remove"), 0); });
			(*menu)->popup(QCursor::pos());
		});
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

} // namespace

void ShowSummaryBox(
		not_null<Window::SessionController*> controller,
		PeerId peerId,
		const QString &title) {
	const auto chatId = BrainChatId(peerId);
	if (chatId.isEmpty()) {
		return;
	}
	controller->showToast(QString::fromUtf8(
		"Yukogram читает чат, это может занять минуту…"));
	Brain::Instance().post(
		Brain::ApiPath(QStringLiteral("/api/chats/"), chatId, QStringLiteral("/summary")),
		QJsonObject(),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			const auto text = result.object.value(
				QStringLiteral("text")).toString().trimmed();
			if (text.isEmpty()) {
				controller->showToast(QString::fromUtf8(
					"Мозг ничего не ответил."));
				return;
			}
			controller->show(Box(
				FillTextBox,
				QString::fromUtf8("Кратко о чате: ") + title,
				text));
		}),
		kLongRequest);
}

void ShowCardBox(
		not_null<Window::SessionController*> controller,
		PeerId peerId,
		const QString &title) {
	const auto chatId = BrainChatId(peerId);
	if (chatId.isEmpty() || !peerIsUser(peerId)) {
		return;
	}
	ShowPersonBox(controller, chatId, title);
}

void ShowPersonBox(
		not_null<Window::SessionController*> controller,
		const QString &key,
		const QString &title) {
	if (key.isEmpty()) {
		return;
	}
	const auto chatId = key;
	Brain::Instance().get(
		Brain::ApiPath(QStringLiteral("/api/people/"), chatId),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			if (result.object.value(QStringLiteral("loading")).toBool()) {
				controller->showToast(QString::fromUtf8(
					"Yukogram ещё читает переписки, попробуйте через минуту."));
				return;
			}
			controller->show(Box(
				FillCardBox,
				controller,
				chatId,
				title,
				result.object.value(QStringLiteral("card")).toString(),
				result.object.value(QStringLiteral("count")).toInt(),
				result.object.value(QStringLiteral("mine")).toInt()));
		}),
		30);
}

void ShowPromisesBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/promises"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(
				FillPromisesBox,
				controller,
				result.object.value(QStringLiteral("open")).toArray()));
		}));
}

} // namespace Yukogram
