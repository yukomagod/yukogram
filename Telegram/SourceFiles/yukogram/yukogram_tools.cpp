// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_tools.h"

#include "base/unique_qptr.h"
#include "lang/lang_keys.h"
#include "settings/settings_common.h"
#include "styles/style_layers.h"
#include "styles/style_settings.h"
#include "styles/style_widgets.h"
#include "ui/boxes/confirm_box.h"
#include "ui/layers/generic_box.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/labels.h"
#include "ui/widgets/popup_menu.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_brain.h"

#include <QtCore/QDateTime>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonObject>

namespace Yukogram {
namespace {

constexpr auto kJournalLines = 80;
constexpr auto kLineLimit = 200;
constexpr auto kLongRequest = 60;

[[nodiscard]] QString Time(qint64 seconds) {
	return seconds
		? QDateTime::fromSecsSinceEpoch(seconds).toString(
			QStringLiteral("dd.MM HH:mm"))
		: QString();
}

[[nodiscard]] QString Clip(QString text, int limit = kLineLimit) {
	text = text.simplified();
	return (text.size() > limit)
		? text.left(limit - 1) + QChar(0x2026)
		: text;
}

[[nodiscard]] QString KindName(const QString &kind) {
	if (kind == QStringLiteral("sent")) {
		return QString::fromUtf8("отправил");
	} else if (kind == QStringLiteral("suggested")) {
		return QString::fromUtf8("предложил");
	} else if (kind == QStringLiteral("skipped")) {
		return QString::fromUtf8("пропустил");
	} else if (kind == QStringLiteral("cancelled")) {
		return QString::fromUtf8("отменил");
	} else if (kind == QStringLiteral("needs_you")) {
		return QString::fromUtf8("позвал вас");
	} else if (kind == QStringLiteral("error")) {
		return QString::fromUtf8("ошибка");
	} else if (kind == QStringLiteral("info")) {
		return QString::fromUtf8("заметка");
	}
	return kind;
}

void DoneToast(
		not_null<Window::SessionController*> controller,
		const ApiResult &result) {
	controller->showToast(result.ok
		? QString::fromUtf8("Готово.")
		: result.error);
}

// ---------------------------------------------------------------- protect

void FillProtectBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject data) {
	box->setTitle(rpl::single(QString::fromUtf8("Защита аккаунта")));
	const auto layout = box->verticalLayout();

	Ui::AddSubsectionTitle(
		layout,
		rpl::single(QString::fromUtf8("Облачный пароль")));
	const auto password = data.value(QStringLiteral("password")).toBool();
	const auto passwordError = data.value(
		QStringLiteral("password_error")).toBool();
	layout->add(
		object_ptr<Ui::FlatLabel>(
			layout,
			rpl::single(QString::fromUtf8(password
				? "Облачный пароль включён."
				: passwordError
				? "Не удалось проверить, включён ли облачный пароль."
				: "Облачный пароль не включён: включите его в настройках "
					"Telegram, это главная защита от захвата аккаунта.")),
			st::boxLabel),
		st::boxRowPadding);
	Ui::AddSkip(layout);

	const auto devicesError = data.value(
		QStringLiteral("devices_error")).toString();
	const auto devices = data.value(QStringLiteral("devices")).toArray();
	Ui::AddSubsectionTitle(
		layout,
		rpl::single(QString::fromUtf8("Устройства")));
	if (!devicesError.isEmpty() || devices.isEmpty()) {
		layout->add(
			object_ptr<Ui::FlatLabel>(
				layout,
				rpl::single(devicesError.isEmpty()
					? QString::fromUtf8("Список устройств пуст.")
					: devicesError),
				st::boxLabel),
			st::boxRowPadding);
	}

	const auto menu = box->lifetime().make_state<
		base::unique_qptr<Ui::PopupMenu>>();
	auto strangers = QJsonArray();
	for (const auto &value : devices) {
		const auto device = value.toObject();
		const auto hash = device.value(QStringLiteral("hash")).toString();
		const auto current = device.value(QStringLiteral("current")).toBool();
		const auto trusted = device.value(QStringLiteral("trusted")).toBool();
		const auto pending = device.value(
			QStringLiteral("pending")).toBool()
			|| device.value(QStringLiteral("unconfirmed")).toBool();
		if (!current && !trusted) {
			strangers.push_back(hash);
		}
		const auto name = device.value(QStringLiteral("device")).toString();
		const auto app = device.value(QStringLiteral("app")).toString();
		auto title = name.isEmpty() ? app : (app.isEmpty() ? name : name + QStringLiteral(", ") + app);
		if (current) {
			title += QString::fromUtf8(" (это устройство)");
		}
		auto label = QStringList();
		const auto place = device.value(QStringLiteral("region")).toString();
		const auto country = device.value(QStringLiteral("country")).toString();
		if (!place.isEmpty() || !country.isEmpty()) {
			label.push_back(place.isEmpty() ? country : place + QStringLiteral(", ") + country);
		}
		const auto active = Time(qint64(device.value(
			QStringLiteral("active")).toDouble()));
		if (!active.isEmpty()) {
			label.push_back(active);
		}
		if (trusted && !current) {
			label.push_back(QString::fromUtf8("свой"));
		} else if (!current) {
			label.push_back(pending
				? QString::fromUtf8("ждёт подтверждения")
				: QString::fromUtf8("чужой"));
		}
		const auto button = Settings::AddButtonWithLabel(
			layout,
			rpl::single(title),
			rpl::single(label.join(QStringLiteral(" · "))),
			st::settingsButtonNoIcon);
		if (current) {
			continue;
		}
		button->setClickedCallback([=] {
			const auto act = [=](const QString &path, QJsonObject body) {
				Brain::Instance().post(
					path,
					body,
					crl::guard(box, [=](ApiResult result) {
						DoneToast(controller, result);
						if (result.ok) {
							box->closeBox();
						}
					}),
					kLongRequest);
			};
			*menu = base::make_unique_q<Ui::PopupMenu>(button.get());
			(*menu)->addAction(
				trusted
					? QString::fromUtf8("Больше не считать своим")
					: QString::fromUtf8("Это я"),
				[=] {
					auto body = QJsonObject();
					body.insert(QStringLiteral("hash"), hash);
					body.insert(QStringLiteral("yes"), !trusted);
					act(QStringLiteral("/api/protect/trust"), body);
				});
			(*menu)->addAction(
				QString::fromUtf8("Выкинуть из аккаунта"),
				[=] {
					auto body = QJsonObject();
					body.insert(QStringLiteral("hash"), hash);
					act(QStringLiteral("/api/protect/kick"), body);
				});
			(*menu)->popup(QCursor::pos());
		});
	}

	Ui::AddSkip(layout);
	Ui::AddSubsectionTitle(
		layout,
		rpl::single(QString::fromUtf8("Действия")));
	Settings::AddButtonWithLabel(
		layout,
		rpl::single(QString::fromUtf8("Выкинуть все чужие устройства")),
		rpl::single(QString::number(strangers.size())),
		st::settingsButtonNoIcon
	)->setClickedCallback([=] {
		if (strangers.isEmpty()) {
			controller->showToast(QString::fromUtf8(
				"Чужих устройств нет."));
			return;
		}
		controller->show(Ui::MakeConfirmBox({
			.text = QString::fromUtf8(
				"Выкинуть из аккаунта %1 устройств, которые вы не отметили "
				"как свои? Они потеряют доступ."
			).arg(strangers.size()),
			.confirmed = [=](Fn<void()> &&close) {
				auto body = QJsonObject();
				body.insert(QStringLiteral("hashes"), strangers);
				Brain::Instance().post(
					QStringLiteral("/api/protect/kick-others"),
					body,
					crl::guard(controller, [=](ApiResult result) {
						DoneToast(controller, result);
					}),
					kLongRequest);
				close();
			},
			.confirmText = QString::fromUtf8("Выкинуть"),
		}));
	});
	Settings::AddButtonWithLabel(
		layout,
		rpl::single(QString::fromUtf8("Показать код входа")),
		rpl::single(QString::fromUtf8("только сейчас, нигде не хранится")),
		st::settingsButtonNoIcon
	)->setClickedCallback([=] {
		Brain::Instance().post(
			QStringLiteral("/api/protect/code"),
			QJsonObject(),
			crl::guard(controller, [=](ApiResult result) {
				controller->showToast(result.ok
					? QString::fromUtf8("Код входа: ")
						+ result.object.value(QStringLiteral("code")).toString()
						+ QString::fromUtf8(" (действует около минуты)")
					: result.error, 20000);
			}));
	});

	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- journal

void FillJournalBox(
		not_null<Ui::GenericBox*> box,
		QJsonArray items) {
	box->setTitle(rpl::single(QString::fromUtf8("Журнал Yukogram")));
	auto lines = QStringList();
	for (auto i = items.size() - 1; i >= 0
		&& lines.size() < kJournalLines; --i) {
		const auto entry = items[i].toObject();
		const auto chat = entry.value(QStringLiteral("chat")).toString();
		const auto text = entry.value(QStringLiteral("text")).toString();
		const auto note = entry.value(QStringLiteral("note")).toString();
		auto line = Time(qint64(entry.value(QStringLiteral("t")).toDouble()))
			+ QStringLiteral("  ")
			+ KindName(entry.value(QStringLiteral("kind")).toString());
		if (!chat.isEmpty()) {
			line += QStringLiteral(" · ") + chat;
		}
		const auto what = text.isEmpty() ? note : text;
		if (!what.isEmpty()) {
			line += QStringLiteral(": ") + Clip(what);
		}
		lines.push_back(line);
	}
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(lines.isEmpty()
			? QString::fromUtf8("Журнал пока пуст.")
			: lines.join(QLatin1Char('\n'))),
		st::boxLabel));
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- tones

void FillToneEditBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject tone) {
	const auto id = tone.value(QStringLiteral("id")).toString();
	box->setTitle(rpl::single(id.isEmpty()
		? QString::fromUtf8("Новый тон")
		: QString::fromUtf8("Тон: ") + tone.value(QStringLiteral("name")).toString()));
	const auto layout = box->verticalLayout();
	const auto emoji = layout->add(
		object_ptr<Ui::InputField>(
			layout,
			st::defaultInputField,
			rpl::single(QString::fromUtf8("Значок (один эмодзи)")),
			tone.value(QStringLiteral("emoji")).toString()),
		st::boxRowPadding);
	const auto name = layout->add(
		object_ptr<Ui::InputField>(
			layout,
			st::defaultInputField,
			rpl::single(QString::fromUtf8("Название")),
			tone.value(QStringLiteral("name")).toString()),
		st::boxRowPadding);
	const auto prompt = layout->add(
		object_ptr<Ui::InputField>(
			layout,
			st::defaultInputField,
			Ui::InputField::Mode::MultiLine,
			rpl::single(QString::fromUtf8(
				"Как отвечать в этом тоне: своими словами, коротко")),
			tone.value(QStringLiteral("prompt")).toString()),
		st::boxRowPadding);

	box->addButton(tr::lng_settings_save(), [=] {
		auto body = QJsonObject();
		body.insert(QStringLiteral("id"), id);
		body.insert(QStringLiteral("emoji"), emoji->getLastText().trimmed());
		body.insert(QStringLiteral("name"), name->getLastText().trimmed());
		body.insert(QStringLiteral("prompt"), prompt->getLastText().trimmed());
		Brain::Instance().post(
			QStringLiteral("/api/tones/save"),
			body,
			crl::guard(box, [=](ApiResult result) {
				controller->showToast(result.ok
					? QString::fromUtf8("Тон сохранён.")
					: result.error);
				if (result.ok) {
					box->closeBox();
				}
			}));
	});
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
	if (!id.isEmpty() && id != QStringLiteral("me")) {
		box->addLeftButton(
			rpl::single(QString::fromUtf8("Удалить")),
			[=] {
				auto body = QJsonObject();
				body.insert(QStringLiteral("id"), id);
				Brain::Instance().post(
					QStringLiteral("/api/tones/delete"),
					body,
					crl::guard(box, [=](ApiResult result) {
						DoneToast(controller, result);
						if (result.ok) {
							box->closeBox();
						}
					}));
			});
	}
}

void FillTonesBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonArray tones) {
	box->setTitle(rpl::single(QString::fromUtf8("Тоны ответа")));
	const auto layout = box->verticalLayout();
	for (const auto &value : tones) {
		const auto tone = value.toObject();
		const auto mark = tone.value(QStringLiteral("emoji")).toString();
		const auto button = Settings::AddButtonWithLabel(
			layout,
			rpl::single((mark.isEmpty() ? QString() : mark + QLatin1Char(' '))
				+ tone.value(QStringLiteral("name")).toString()),
			rpl::single(tone.value(QStringLiteral("argue")).toBool()
				? QString::fromUtf8("спор")
				: QString()),
			st::settingsButtonNoIcon);
		button->setClickedCallback([=] {
			controller->show(Box(FillToneEditBox, controller, tone));
		});
	}
	box->addLeftButton(
		rpl::single(QString::fromUtf8("Новый тон")),
		[=] {
			controller->show(Box(
				FillToneEditBox,
				controller,
				QJsonObject()));
		});
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

} // namespace

void ShowProtectBox(not_null<Window::SessionController*> controller) {
	controller->showToast(QString::fromUtf8("Спрашиваю у Telegram…"));
	Brain::Instance().get(
		QStringLiteral("/api/protect"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillProtectBox, controller, result.object));
		}),
		kLongRequest);
}

void ShowJournalBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/journal"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(
				FillJournalBox,
				result.object.value(QStringLiteral("items")).toArray()));
		}),
		kLongRequest);
}

void ShowTonesBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/tones"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(
				FillTonesBox,
				controller,
				result.object.value(QStringLiteral("tones")).toArray()));
		}));
}

} // namespace Yukogram
