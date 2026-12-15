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
#include <QtCore/QJsonValue>
#include <QtCore/QUrl>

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
	box->setWidth(kBoxWidth);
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
	box->setWidth(kBoxWidth);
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

// ---------------------------------------------------------------- settings

struct Row {
	QString section;
	QString key;
	QString label;
	bool number = false;
	int lowest = 0;
	int highest = 0;
};

[[nodiscard]] std::vector<Row> SettingsRows() {
	const auto Utf = [](const char *text) { return QString::fromUtf8(text); };
	const auto toggle = [&](const char *section, const char *key, const char *label) {
		return Row{ Utf(section), QString::fromLatin1(key), Utf(label) };
	};
	const auto number = [&](const char *section, const char *key, const char *label, int lowest, int highest) {
		return Row{ Utf(section), QString::fromLatin1(key), Utf(label), true, lowest, highest };
	};
	return {
		toggle("Подсказки", "auto_suggest", "Предлагать варианты сразу на новое сообщение"),
		number("Подсказки", "variants", "Сколько вариантов предлагать", 1, 5),
		number("Подсказки", "history_len", "Сколько последних сообщений видит ИИ", 10, 200),
		toggle("Подсказки", "consider_person", "Учитывать, какой человек собеседник"),
		toggle("Подсказки", "style_polish", "Подгонять знаки и заглавные под мои привычки"),
		toggle("Подсказки", "see_photos", "Показывать ИИ фото из сообщений собеседника"),
		toggle("Подсказки", "hear_voice", "Расшифровывать голосовые и кружки"),
		toggle("Подсказки", "see_videos", "Смотреть видео, гифки и кружки"),
		toggle("Подсказки", "see_stickers", "Смотреть стикеры"),
		toggle("Подсказки", "react_on", "Ставить реакции, если я сам так делаю"),
		toggle("Подсказки", "stickers_on", "Отвечать моими стикерами"),
		toggle("Авто-ответы", "auto_typing", "Показывать «печатает…»"),
		toggle("Авто-ответы", "auto_mark_read", "Отмечать прочитанным"),
		toggle("Авто-ответы", "auto_ask_if_unsure", "Звать меня, если не уверен"),
		toggle("Авто-ответы", "groups_only_mentions", "В группах отвечать только на упоминания"),
		number("Авто-ответы", "wait_typing", "Сколько секунд ждать, пока допишут", 0, 120),
		number("Авто-ответы", "auto_delay_min", "Пауза перед ответом, от (сек)", 0, 3600),
		number("Авто-ответы", "auto_delay_max", "Пауза перед ответом, до (сек)", 0, 3600),
		number("Авто-ответы", "typing_speed", "Скорость «печати» (символов в сек)", 1, 60),
		number("Авто-ответы", "typing_max", "Дольше сколько секунд не «печатать»", 1, 120),
		number("Авто-ответы", "typing_gap", "Пауза между сообщениями серии (сек)", 0, 60),
		toggle("Отправка из подсказок", "send_typing", "Показывать «печатает…» при отправке"),
		number("Отправка из подсказок", "send_delay_min", "Пауза перед отправкой, от (сек)", 0, 3600),
		number("Отправка из подсказок", "send_delay_max", "Пауза перед отправкой, до (сек)", 0, 3600),
		toggle("Уведомления", "notify", "Уведомления от Yukogram"),
		toggle("Уведомления", "sound", "Со звуком"),
		toggle("Уведомления", "notify_deleted", "Сообщать об удалённых сообщениях"),
		toggle("Уведомления", "quiet_on", "Тихие часы"),
		number("Авто-ответы", "auto_max_per_hour", "Не больше авто-ответов в час", 1, 100),
		number("Авто-ответы", "auto_pause_on_manual", "Минут молчать после моего сообщения", 0, 240),
		toggle("Защита", "protect_links", "Проверять ссылки в сообщениях"),
		toggle("Защита", "protect_account", "Следить за входами в аккаунт"),
		toggle("Защита", "protect_scam", "Антимошенник"),
		toggle("Защита", "protect_scam_ai", "Claude дочитывает подозрительное"),
		number("Защита", "protect_ai_daily", "Проверок Claude в день", 0, 500),
		toggle("Защита", "filecheck_auto", "Проверять присланные файлы"),
		toggle("Защита", "filecheck_notify", "Предупреждать об опасных файлах"),
		toggle("Защита", "filecheck_defender", "Проверять ещё и Защитником Windows"),
		number("Защита", "filecheck_max_mb", "Проверять файлы до (МБ)", 1, 200),
		toggle("Прочее", "promises_on", "Замечать обещания и напоминать"),
		toggle("Прочее", "digest_on", "Итоги дня уведомлением"),
		toggle("Прочее", "auto_learn", "Раз в сутки докачивать новые сообщения для стиля"),
		toggle("Прочее", "archive_on", "Сохранять удалённые и изменённые сообщения"),
		toggle("Прочее", "archive_photos", "Сохранять и фото из личек"),
		number("Прочее", "archive_days", "Сколько дней хранить сообщения", 1, 3650),
		toggle("Прочее", "journal_texts", "Хранить тексты в журнале"),
		number("Прочее", "journal_days", "Сколько дней хранить журнал", 1, 365),
		toggle("Лимиты ИИ", "limit_guard", "Беречь лимит Claude"),
		number("Лимиты ИИ", "daily_max_calls", "Запросов к ИИ в день (0: без лимита)", 0, 5000),
	};
}

void SaveSetting(
		not_null<Window::SessionController*> controller,
		const QString &key,
		const QJsonValue &value,
		Fn<void(bool)> done = nullptr) {
	auto body = QJsonObject();
	body.insert(key, value);
	Brain::Instance().post(
		QStringLiteral("/api/settings"),
		body,
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
			}
			if (done) {
				done(result.ok);
			}
		}));
}

void FillNumberBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QString key,
		QString label,
		int value,
		int lowest,
		int highest) {
	box->setTitle(rpl::single(label));
	box->setWidth(kBoxWidth);
	const auto field = box->addRow(object_ptr<Ui::InputField>(
		box,
		st::defaultInputField,
		rpl::single(QString::fromUtf8("От %1 до %2").arg(lowest).arg(highest)),
		QString::number(value)));
	box->addButton(tr::lng_settings_save(), [=] {
		auto ok = false;
		const auto number = field->getLastText().trimmed().toInt(&ok);
		if (!ok || number < lowest || number > highest) {
			field->showError();
			controller->showToast(QString::fromUtf8(
				"Нужно число от %1 до %2.").arg(lowest).arg(highest));
			return;
		}
		SaveSetting(controller, key, number, crl::guard(box, [=](bool saved) {
			if (saved) {
				controller->showToast(QString::fromUtf8("Сохранено."));
				box->closeBox();
			}
		}));
	});
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
}

void FillBrainSettingsBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject settings) {
	box->setTitle(rpl::single(QString::fromUtf8("Настройки мозга")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	auto section = QString();
	for (const auto &row : SettingsRows()) {
		if (row.section != section) {
			section = row.section;
			Ui::AddSkip(layout);
			Ui::AddSubsectionTitle(layout, rpl::single(section));
		}
		if (row.number) {
			const auto value = settings.value(row.key).toInt(row.lowest);
			Settings::AddButtonWithLabel(
				layout,
				rpl::single(row.label),
				rpl::single(QString::number(value)),
				st::settingsButtonNoIcon
			)->setClickedCallback([=] {
				controller->show(Box(
					FillNumberBox,
					controller,
					row.key,
					row.label,
					value,
					row.lowest,
					row.highest));
			});
		} else {
			const auto button = layout->add(object_ptr<Ui::SettingsButton>(
				layout,
				rpl::single(row.label),
				st::settingsButtonNoIcon));
			button->toggleOn(
				rpl::single(settings.value(row.key).toBool())
			)->toggledChanges(
			) | rpl::on_next([=](bool on) {
				SaveSetting(controller, row.key, on);
			}, button->lifetime());
		}
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- digest

void FillDigestBox(
		not_null<Ui::GenericBox*> box,
		QJsonObject data) {
	box->setTitle(rpl::single(QString::fromUtf8("Итоги дня: ")
		+ data.value(QStringLiteral("date")).toString()));
	box->setWidth(kBoxWidth);
	auto lines = QStringList();
	const auto sent = data.value(QStringLiteral("auto_sent")).toInt();
	lines.push_back(QString::fromUtf8("Ответил сам: %1").arg(sent));
	for (const auto &value : data.value(QStringLiteral("auto_chats")).toArray()) {
		const auto pair = value.toArray();
		if (pair.size() == 2) {
			lines.push_back(QString::fromUtf8("   %1: %2"
			).arg(pair[0].toString()).arg(pair[1].toInt()));
		}
	}
	const auto needs = data.value(QStringLiteral("needs_you")).toArray();
	lines.push_back(QString());
	lines.push_back(QString::fromUtf8("Звал вас: %1").arg(needs.size()));
	for (const auto &value : needs) {
		const auto item = value.toObject();
		const auto note = item.value(QStringLiteral("note")).toString();
		const auto text = item.value(QStringLiteral("text")).toString();
		lines.push_back(QStringLiteral("   ")
			+ item.value(QStringLiteral("chat")).toString()
			+ QStringLiteral(": ") + Clip(note.isEmpty() ? text : note));
	}
	const auto waiting = data.value(QStringLiteral("waiting")).toArray();
	lines.push_back(QString());
	lines.push_back(QString::fromUtf8("Ждут ответа: %1").arg(waiting.size()));
	for (const auto &value : waiting) {
		const auto item = value.toObject();
		lines.push_back(QStringLiteral("   ")
			+ item.value(QStringLiteral("name")).toString()
			+ QStringLiteral(" (") + QString::number(item.value(
				QStringLiteral("unread")).toInt()) + QStringLiteral("): ")
			+ Clip(item.value(QStringLiteral("last")).toString(), 120));
	}
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(lines.join(QLatin1Char('\n'))),
		st::boxLabel));
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- files

[[nodiscard]] QString StatusMark(const QString &status) {
	if (status == QStringLiteral("danger")
		|| status == QStringLiteral("virus")
		|| status == QStringLiteral("malware")) {
		return QString::fromUtf8("⛔");
	} else if (status == QStringLiteral("warn")
		|| status == QStringLiteral("suspicious")) {
		return QString::fromUtf8("⚠");
	} else if (status == QStringLiteral("safe")
		|| status == QStringLiteral("clean")
		|| status == QStringLiteral("ok")) {
		return QString::fromUtf8("✓");
	} else if (status == QStringLiteral("checking")) {
		return QString::fromUtf8("…");
	}
	return status;
}

void FillFilesBox(
		not_null<Ui::GenericBox*> box,
		QJsonArray items) {
	box->setTitle(rpl::single(QString::fromUtf8("Проверка файлов")));
	box->setWidth(kBoxWidth);
	auto lines = QStringList();
	for (const auto &value : items) {
		const auto item = value.toObject();
		auto line = Time(qint64(item.value(QStringLiteral("t")).toDouble()))
			+ QStringLiteral("  ")
			+ StatusMark(item.value(QStringLiteral("status")).toString())
			+ QStringLiteral(" ")
			+ Clip(item.value(QStringLiteral("name")).toString(), 80);
		const auto title = item.value(QStringLiteral("title")).toString();
		if (!title.isEmpty()) {
			line += QStringLiteral(" — ") + Clip(title, 100);
		}
		const auto chat = item.value(QStringLiteral("chat")).toString();
		if (!chat.isEmpty()) {
			line += QStringLiteral(" (") + chat + QStringLiteral(")");
		}
		lines.push_back(line);
	}
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(lines.isEmpty()
			? QString::fromUtf8("Проверенных файлов пока нет.")
			: lines.join(QLatin1Char('\n'))),
		st::boxLabel));
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- style

void FillStyleBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject data) {
	box->setTitle(rpl::single(QString::fromUtf8("Обучение стилю")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	const auto error = data.value(QStringLiteral("error")).toString();
	auto lines = QStringList();
	if (!error.isEmpty()) {
		lines.push_back(error);
	} else if (data.value(QStringLiteral("loading")).toBool()) {
		lines.push_back(QString::fromUtf8(
			"Yukogram ещё читает выученные переписки, попробуйте через минуту."));
	} else {
		const auto sources = data.value(QStringLiteral("sources")).toArray();
		auto messages = 0, mine = 0;
		for (const auto &value : sources) {
			messages += value.toObject().value(QStringLiteral("count")).toInt();
			mine += value.toObject().value(QStringLiteral("mine")).toInt();
		}
		lines.push_back(QString::fromUtf8(
			"Источников: %1, сообщений: %2, ваших из них: %3. Пар «сообщение — ваш ответ»: %4."
		).arg(sources.size()).arg(messages).arg(mine
		).arg(data.value(QStringLiteral("pairs")).toInt()));
		const auto profile = data.value(QStringLiteral("profile"));
		const auto hasProfile = profile.isObject()
			? !profile.toObject().isEmpty()
			: !profile.toString().isEmpty();
		lines.push_back(hasProfile
			? QString::fromUtf8("Портрет стиля есть.")
			: QString::fromUtf8("Портрета стиля пока нет."));
		const auto statsText = data.value(QStringLiteral("stats_text")).toString().trimmed();
		if (!statsText.isEmpty()) {
			lines.push_back(statsText);
		}
		const auto learning = data.value(QStringLiteral("learning")).toObject();
		if (learning.value(QStringLiteral("running")).toBool()) {
			lines.push_back(QString::fromUtf8("Дообучение идёт: %1 из %2 чатов, сейчас: %3."
			).arg(learning.value(QStringLiteral("done")).toInt()
			).arg(learning.value(QStringLiteral("total")).toInt()
			).arg(learning.value(QStringLiteral("current")).toString()));
		}
		lines.push_back(QString());
		auto shown = 0;
		for (const auto &value : sources) {
			if (++shown > 30) {
				break;
			}
			const auto source = value.toObject();
			lines.push_back(QStringLiteral("• ")
				+ Clip(source.value(QStringLiteral("title")).toString(), 60)
				+ QString::fromUtf8(": %1 сообщений, ваших %2"
				).arg(source.value(QStringLiteral("count")).toInt()
				).arg(source.value(QStringLiteral("mine")).toInt()));
		}
	}
	layout->add(
		object_ptr<Ui::FlatLabel>(
			layout,
			rpl::single(lines.join(QLatin1Char('\n'))),
			st::boxLabel),
		st::boxRowPadding);

	auto peers = QJsonArray();
	for (const auto &value : data.value(QStringLiteral("sources")).toArray()) {
		const auto source = value.toObject();
		if (source.value(QStringLiteral("origin")).toString()
				== QStringLiteral("telegram")
			&& !source.value(QStringLiteral("peer")).toString().isEmpty()) {
			peers.push_back(source.value(QStringLiteral("peer")).toString());
		}
	}
	Ui::AddSkip(layout);
	Settings::AddButtonWithLabel(
		layout,
		rpl::single(QString::fromUtf8("Дообучить новые сообщения")),
		rpl::single(QString::fromUtf8("чатов из Telegram: %1").arg(peers.size())),
		st::settingsButtonNoIcon
	)->setClickedCallback([=] {
		if (peers.isEmpty()) {
			controller->showToast(QString::fromUtf8(
				"Выученных из Telegram чатов нет: сначала обучите стиль в окне Yukogram."));
			return;
		}
		auto body = QJsonObject();
		body.insert(QStringLiteral("chats"), peers);
		body.insert(QStringLiteral("limit"), 0);
		body.insert(QStringLiteral("only_new"), true);
		Brain::Instance().post(
			QStringLiteral("/api/style/learn"),
			body,
			crl::guard(controller, [=](ApiResult result) {
				controller->showToast(result.ok
					? QString::fromUtf8("Дообучение запущено, ход виден в состоянии мозга.")
					: result.error);
			}),
			kLongRequest);
	});
	Settings::AddButtonWithLabel(
		layout,
		rpl::single(QString::fromUtf8("Пересобрать портрет стиля (ИИ)")),
		rpl::single(QString::fromUtf8("может занять минуты")),
		st::settingsButtonNoIcon
	)->setClickedCallback([=] {
		controller->showToast(QString::fromUtf8("ИИ пишет портрет стиля…"));
		Brain::Instance().post(
			QStringLiteral("/api/style/profile/build"),
			QJsonObject(),
			crl::guard(controller, [=](ApiResult result) {
				controller->showToast(result.ok
					? QString::fromUtf8("Портрет стиля обновлён.")
					: result.error);
			}),
			300);
	});
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- archive

[[nodiscard]] QString ArchiveText(const QJsonArray &items) {
	auto lines = QStringList();
	for (const auto &value : items) {
		if (lines.size() >= 60) {
			break;
		}
		const auto item = value.toObject();
		const auto media = item.value(QStringLiteral("media")).toString();
		const auto text = item.value(QStringLiteral("text")).toString();
		const auto edits = item.value(QStringLiteral("edits"));
		const auto editCount = edits.isArray()
			? edits.toArray().size()
			: edits.toInt();
		auto line = Time(qint64(item.value(QStringLiteral("t")).toDouble()))
			+ QStringLiteral("  ");
		if (item.value(QStringLiteral("deleted")).toBool()) {
			line += QString::fromUtf8("[удалено] ");
		}
		const auto chat = item.value(QStringLiteral("chat_name")).toString();
		if (!chat.isEmpty()) {
			line += chat + QStringLiteral(": ");
		}
		line += Clip(text.isEmpty()
			? (media.isEmpty() ? QString() : QStringLiteral("[") + media + QStringLiteral("]"))
			: text);
		if (editCount > 0) {
			line += QString::fromUtf8(" (правок: %1)").arg(editCount);
		}
		lines.push_back(line);
	}
	return lines.isEmpty()
		? QString::fromUtf8("Ничего не найдено.")
		: lines.join(QLatin1Char('\n'));
}

void FillArchiveBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QString chatId,
		QJsonArray items) {
	box->setTitle(rpl::single(QString::fromUtf8("Сохранённые сообщения")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	const auto field = layout->add(
		object_ptr<Ui::InputField>(
			layout,
			st::defaultInputField,
			rpl::single(QString::fromUtf8("Поиск по тексту")),
			QString()),
		st::boxRowPadding);
	Ui::AddSkip(layout);
	const auto results = layout->add(
		object_ptr<Ui::FlatLabel>(
			layout,
			rpl::single(ArchiveText(items)),
			st::boxLabel),
		st::boxRowPadding);
	const auto search = [=] {
		const auto query = field->getLastText().trimmed();
		auto path = query.isEmpty()
			? QStringLiteral("/api/archive?kind=all")
			: QStringLiteral("/api/archive/search?q=")
				+ QString::fromLatin1(QUrl::toPercentEncoding(query));
		if (!chatId.isEmpty()) {
			path += (path.contains(QLatin1Char('?'))
				? QStringLiteral("&chat=")
				: QStringLiteral("?chat="))
				+ QString::fromLatin1(QUrl::toPercentEncoding(chatId));
		}
		Brain::Instance().get(
			path,
			crl::guard(box, [=](ApiResult result) {
				if (!result.ok) {
					controller->showToast(result.error);
					return;
				}
				results->setText(ArchiveText(
					result.object.value(QStringLiteral("items")).toArray()));
			}),
			kLongRequest);
	};
	field->submits(
	) | rpl::on_next(search, field->lifetime());
	box->addButton(rpl::single(QString::fromUtf8("Найти")), search);
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
	box->addLeftButton(
		rpl::single(chatId.isEmpty()
			? QString::fromUtf8("Очистить всю копию")
			: QString::fromUtf8("Очистить копию чата")),
		[=] {
			controller->show(Ui::MakeConfirmBox({
				.text = chatId.isEmpty()
					? QString::fromUtf8("Стереть всю сохранённую копию "
						"сообщений? Это нельзя отменить.")
					: QString::fromUtf8("Стереть сохранённую копию этого "
						"чата? Это нельзя отменить."),
				.confirmed = [=](Fn<void()> &&close) {
					auto body = QJsonObject();
					body.insert(QStringLiteral("chat"), chatId);
					Brain::Instance().post(
						chatId.isEmpty()
							? QStringLiteral("/api/archive/clear")
							: QStringLiteral("/api/archive/clear_chat"),
						body,
						crl::guard(controller, [=](ApiResult result) {
							controller->showToast(result.ok
								? QString::fromUtf8("Копия очищена.")
								: result.error);
						}),
						kLongRequest);
					close();
					box->closeBox();
				},
				.confirmText = QString::fromUtf8("Стереть"),
			}));
		});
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
	box->setWidth(kBoxWidth);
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
	box->setWidth(kBoxWidth);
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
	box->addLeftButton(
		rpl::single(QString::fromUtf8("Вернуть стандартные")),
		[=] {
			controller->show(Ui::MakeConfirmBox({
				.text = QString::fromUtf8("Вернуть стандартные тоны? Свои "
					"тоны и правки пропадут."),
				.confirmed = [=](Fn<void()> &&close) {
					Brain::Instance().post(
						QStringLiteral("/api/tones/reset"),
						QJsonObject(),
						crl::guard(controller, [=](ApiResult result) {
							controller->showToast(result.ok
								? QString::fromUtf8("Тоны возвращены.")
								: result.error);
						}));
					close();
					box->closeBox();
				},
				.confirmText = QString::fromUtf8("Вернуть"),
			}));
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

void ShowBrainSettingsBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/state"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(
				FillBrainSettingsBox,
				controller,
				result.object.value(QStringLiteral("settings")).toObject()));
		}));
}

void ShowDigestBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/digest"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillDigestBox, result.object));
		}),
		kLongRequest);
}

void ShowFilesBox(
		not_null<Window::SessionController*> controller,
		const QString &chatId) {
	Brain::Instance().get(
		QStringLiteral("/api/filecheck/history"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			auto items = result.object.value(QStringLiteral("items")).toArray();
			if (!chatId.isEmpty()) {
				auto filtered = QJsonArray();
				for (const auto &value : items) {
					if (value.toObject().value(QStringLiteral("cid"))
							.toVariant().toString() == chatId) {
						filtered.push_back(value);
					}
				}
				items = filtered;
			}
			controller->show(Box(FillFilesBox, items));
		}));
}

void ShowStyleBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/style"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillStyleBox, controller, result.object));
		}),
		kLongRequest);
}

void ShowArchiveBox(
		not_null<Window::SessionController*> controller,
		const QString &chatId) {
	auto path = QStringLiteral("/api/archive?kind=all");
	if (!chatId.isEmpty()) {
		path += QStringLiteral("&chat=")
			+ QString::fromLatin1(QUrl::toPercentEncoding(chatId));
	}
	Brain::Instance().get(
		path,
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(
				FillArchiveBox,
				controller,
				chatId,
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
