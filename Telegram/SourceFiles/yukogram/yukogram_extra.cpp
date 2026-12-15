// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_extra.h"

#include "core/file_utilities.h"
#include "data/data_peer.h"
#include "history/history.h"
#include "history/history_item.h"
#include "lang/lang_keys.h"
#include "mainwindow.h"
#include "settings/settings_common.h"
#include "styles/style_layers.h"
#include "styles/style_menu_icons.h"
#include "styles/style_settings.h"
#include "ui/boxes/confirm_box.h"
#include "ui/layers/generic_box.h"
#include "ui/rp_widget.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/checkbox.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/fields/password_input.h"
#include "ui/widgets/labels.h"
#include "ui/widgets/popup_menu.h"
#include "ui/wrap/padding_wrap.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_boxes.h"
#include "yukogram/yukogram_brain.h"
#include "yukogram/yukogram_chat.h"

#include <QtCore/QDateTime>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonObject>

#include <algorithm>
#include <memory>

namespace Yukogram {
namespace {

constexpr auto kLongRequest = 300;
constexpr auto kMaxUpload = 1024LL * 1024 * 1024;

[[nodiscard]] QString U(const char *text) {
	return QString::fromUtf8(text);
}

[[nodiscard]] QString Clip(QString text, int limit) {
	text = text.simplified();
	return (text.size() > limit)
		? text.left(limit - 1) + QChar(0x2026)
		: text;
}

void Toast(
		not_null<Window::SessionController*> controller,
		const ApiResult &result,
		const QString &done) {
	controller->showToast(result.ok ? done : result.error);
}

void ShowText(
		not_null<Window::SessionController*> controller,
		const QString &title,
		const QString &text) {
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setTitle(rpl::single(title));
		box->setWidth(kBoxWidth);
		box->addRow(object_ptr<Ui::FlatLabel>(
			box,
			rpl::single(text),
			st::boxLabel));
		box->addButton(tr::lng_close(), [=] { box->closeBox(); });
	}));
}

// PasswordInput is not an RpWidget: it lives inside a plain wrapper.
[[nodiscard]] not_null<Ui::PasswordInput*> AddSecretField(
		not_null<Ui::VerticalLayout*> layout,
		const QString &placeholder) {
	const auto height = st::defaultInputField.heightMin;
	const auto wrap = layout->add(
		object_ptr<Ui::FixedHeightWidget>(layout, height),
		st::boxRowPadding);
	const auto field = Ui::CreateChild<Ui::PasswordInput>(
		wrap,
		st::defaultInputField,
		rpl::single(placeholder));
	wrap->widthValue(
	) | rpl::on_next([=](int width) {
		field->setGeometry(0, 0, width, height);
	}, field->lifetime());
	return field;
}

[[nodiscard]] not_null<Ui::InputField*> AddField(
		not_null<Ui::VerticalLayout*> layout,
		const QString &placeholder,
		const QString &value = QString(),
		bool multiline = false) {
	if (multiline) {
		return layout->add(
			object_ptr<Ui::InputField>(
				layout,
				st::defaultInputField,
				Ui::InputField::Mode::MultiLine,
				rpl::single(placeholder),
				value),
			st::boxRowPadding);
	}
	return layout->add(
		object_ptr<Ui::InputField>(
			layout,
			st::defaultInputField,
			rpl::single(placeholder),
			value),
		st::boxRowPadding);
}

// ---------------------------------------------------------------- prompt

void FillPromptBox(
		not_null<Ui::GenericBox*> box,
		QJsonObject data) {
	box->setTitle(rpl::single(U("Что видел ИИ")));
	box->setWidth(kBoxWidth);
	auto lines = QStringList();
	for (auto i = data.begin(); i != data.end(); ++i) {
		if (i.key() == QStringLiteral("t")) {
			continue;
		}
		auto text = QString();
		if (i.value().isString()) {
			text = i.value().toString();
		} else if (i.value().isArray() || i.value().isObject()) {
			text = QString::fromUtf8(QJsonDocument(
				i.value().isArray()
					? QJsonDocument(i.value().toArray())
					: QJsonDocument(i.value().toObject())
			).toJson(QJsonDocument::Indented));
		} else {
			text = i.value().toVariant().toString();
		}
		if (text.trimmed().isEmpty()) {
			continue;
		}
		lines.push_back(QStringLiteral("— ") + i.key() + QStringLiteral(" —"));
		lines.push_back(text.trimmed().left(6000));
		lines.push_back(QString());
	}
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(lines.isEmpty()
			? U("Мозг ничего не хранит об этом ответе.")
			: lines.join(QLatin1Char('\n'))),
		st::boxLabel));
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- sandbox

[[nodiscard]] QString VariantsText(const QJsonObject &result) {
	auto lines = QStringList();
	auto number = 0;
	for (const auto &value : result.value(QStringLiteral("variants")).toArray()) {
		auto messages = QStringList();
		for (const auto &message : value.toObject()
				.value(QStringLiteral("messages")).toArray()) {
			messages.push_back(message.toString());
		}
		lines.push_back(U("%1) %2").arg(++number).arg(
			messages.join(QStringLiteral("\n    "))));
	}
	if (lines.isEmpty()) {
		lines.push_back(U("Мозг не предложил ни одного варианта."));
	}
	if (result.value(QStringLiteral("needs_you")).toBool()) {
		lines.push_back(QString());
		lines.push_back(U("Лучше ответить самому: ")
			+ result.value(QStringLiteral("reason")).toString());
	}
	return lines.join(QLatin1Char('\n'));
}

void FillSandboxBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller) {
	box->setTitle(rpl::single(U("Проверить ИИ на примере")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Напишите, что вам прислали (можно несколько строк), "
			"и Yukogram ответит так, как ответил бы вам. Ничего никому "
			"не отправляется.")),
		st::boxDividerLabel));
	const auto lines = AddField(layout, U("Что прислали"), QString(), true);
	const auto who = AddField(layout, U("Кто прислал (необязательно)"));
	const auto hint = AddField(layout, U("Что хотите сказать (необязательно)"));
	box->setFocusCallback([=] { lines->setFocusFast(); });
	box->addButton(rpl::single(U("Ответить")), [=] {
		const auto text = lines->getLastText().trimmed();
		if (text.isEmpty()) {
			lines->showError();
			return;
		}
		controller->showToast(U("ИИ думает…"));
		auto body = QJsonObject();
		body.insert(QStringLiteral("lines"), text);
		body.insert(QStringLiteral("who"), who->getLastText().trimmed());
		body.insert(QStringLiteral("hint"), hint->getLastText().trimmed());
		Brain::Instance().post(
			QStringLiteral("/api/sandbox"),
			body,
			crl::guard(controller, [=](ApiResult result) {
				if (!result.ok) {
					controller->showToast(result.error);
					return;
				}
				ShowText(
					controller,
					U("Как бы ответил Yukogram"),
					VariantsText(result.object));
			}),
			kLongRequest);
	});
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- people

void FillPeopleBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonArray people) {
	box->setTitle(rpl::single(U("Собеседники")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	if (people.isEmpty()) {
		box->addRow(object_ptr<Ui::FlatLabel>(
			box,
			rpl::single(U("Собеседников пока нет: сначала обучите стиль.")),
			st::boxLabel));
	}
	for (const auto &value : people) {
		const auto person = value.toObject();
		const auto key = person.value(QStringLiteral("key")).toString();
		const auto name = person.value(QStringLiteral("name")).toString();
		Settings::AddButtonWithLabel(
			layout,
			rpl::single(Clip(name.isEmpty() ? key : name, 60)),
			rpl::single(U("%1 ваших%2").arg(
				QString::number(person.value(QStringLiteral("mine")).toInt()),
				person.value(QStringLiteral("card")).toBool()
					? U(", есть карточка") : QString())),
			st::settingsButtonNoIcon
		)->setClickedCallback([=] {
			ShowPersonBox(controller, key, name);
		});
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- style

void UploadExport(
		not_null<Window::SessionController*> controller,
		const QString &path,
		Fn<void()> done) {
	const auto info = QFileInfo(path);
	if (!info.exists() || info.size() <= 0) {
		controller->showToast(U("Файл пустой или не найден."));
		return;
	}
	if (info.size() > kMaxUpload) {
		controller->showToast(U("Файл больше 1 ГБ: сделайте выгрузку без "
			"фото и видео."));
		return;
	}
	auto file = QFile(path);
	if (!file.open(QIODevice::ReadOnly)) {
		controller->showToast(U("Не получилось прочитать файл."));
		return;
	}
	auto bytes = std::make_shared<QByteArray>(file.readAll());
	controller->showToast(U("Загружаю в мозг…"));
	Brain::Instance().upload(
		QStringLiteral("/api/style/upload"),
		info.fileName(),
		bytes,
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			auto added = QStringList();
			for (const auto &value : result.object
					.value(QStringLiteral("added")).toArray()) {
				const auto item = value.toObject();
				added.push_back(U("%1 (%2)").arg(
					item.value(QStringLiteral("title")).toString(),
					QString::number(item.value(QStringLiteral("count")).toInt())));
			}
			controller->showToast(added.isEmpty()
				? U("Готово.")
				: U("Добавлено: ") + added.join(QStringLiteral(", ")));
			if (done) {
				done();
			}
		}));
}

void FillOwnerBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonArray authors) {
	box->setTitle(rpl::single(U("Кто вы в этих переписках")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Выберите себя среди авторов сообщений: по ним Yukogram "
			"учится писать, как вы.")),
		st::boxDividerLabel));
	for (const auto &value : authors) {
		const auto author = value.toObject();
		const auto key = author.value(QStringLiteral("key")).toString();
		Settings::AddButtonWithLabel(
			layout,
			rpl::single(Clip(author.value(QStringLiteral("name")).toString(), 60)),
			rpl::single(U("%1 сообщ., чатов %2").arg(
				QString::number(author.value(QStringLiteral("count")).toInt()),
				QString::number(author.value(QStringLiteral("chats")).toInt()))),
			st::settingsButtonNoIcon
		)->setClickedCallback([=] {
			auto body = QJsonObject();
			body.insert(QStringLiteral("key"), key);
			Brain::Instance().post(
				QStringLiteral("/api/style/owner"),
				body,
				crl::guard(controller, [=](ApiResult result) {
					Toast(controller, result, U("Запомнил."));
					if (result.ok) {
						box->closeBox();
					}
				}),
				kLongRequest);
		});
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

void FillProfileBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QString profile) {
	box->setTitle(rpl::single(U("Портрет стиля")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Как вы пишете: Yukogram держит это в уме при каждом "
			"ответе. Можно поправить руками.")),
		st::boxDividerLabel));
	const auto field = AddField(layout, U("Портрет пока пустой"), profile, true);
	box->addButton(tr::lng_settings_save(), [=] {
		auto body = QJsonObject();
		body.insert(QStringLiteral("text"), field->getLastText());
		Brain::Instance().post(
			QStringLiteral("/api/style/profile"),
			body,
			crl::guard(controller, [=](ApiResult result) {
				Toast(controller, result, U("Сохранено."));
				if (result.ok) {
					box->closeBox();
				}
			}),
			kLongRequest);
	});
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
}

void FillStyleToolsBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject data) {
	box->setTitle(rpl::single(U("Источники стиля")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	const auto reopen = [=] {
		box->closeBox();
		ShowStyleToolsBox(controller);
	};
	Settings::AddButtonWithLabel(
		layout,
		rpl::single(U("Добавить выгрузку чата")),
		rpl::single(U("JSON или zip из Telegram")),
		st::settingsButtonNoIcon
	)->setClickedCallback([=] {
		FileDialog::GetOpenPath(
			controller->widget().get(),
			U("Выгрузка чата из Telegram"),
			QString(),
			crl::guard(controller, [=](FileDialog::OpenResult &&result) {
				if (!result.paths.isEmpty()) {
					UploadExport(controller, result.paths.front(), reopen);
				}
			}));
	});
	const auto authors = data.value(QStringLiteral("authors")).toArray();
	if (data.value(QStringLiteral("needs_owner")).toBool()
		&& !authors.isEmpty()) {
		Settings::AddButtonWithLabel(
			layout,
			rpl::single(U("Кто вы в выгрузках")),
			rpl::single(U("нужно выбрать")),
			st::settingsButtonNoIcon
		)->setClickedCallback([=] {
			controller->show(Box(FillOwnerBox, controller, authors));
		});
	}
	const auto profile = data.value(QStringLiteral("profile")).toString();
	Settings::AddButtonWithLabel(
		layout,
		rpl::single(U("Портрет стиля вручную")),
		rpl::single(profile.isEmpty() ? U("пусто") : U("править")),
		st::settingsButtonNoIcon
	)->setClickedCallback([=] {
		controller->show(Box(FillProfileBox, controller, profile));
	});
	Ui::AddSkip(layout);
	Ui::AddSubsectionTitle(layout, rpl::single(U("Убрать источник")));
	for (const auto &value : data.value(QStringLiteral("sources")).toArray()) {
		const auto source = value.toObject();
		const auto id = source.value(QStringLiteral("id")).toString();
		const auto title = source.value(QStringLiteral("title")).toString();
		Settings::AddButtonWithLabel(
			layout,
			rpl::single(Clip(title, 60)),
			rpl::single(U("%1 сообщ., ваших %2").arg(
				QString::number(source.value(QStringLiteral("count")).toInt()),
				QString::number(source.value(QStringLiteral("mine")).toInt()))),
			st::settingsButtonNoIcon
		)->setClickedCallback([=] {
			controller->show(Ui::MakeConfirmBox({
				.text = U("Убрать «%1» из того, чему учится Yukogram?"
				).arg(title),
				.confirmed = [=](Fn<void()> &&close) {
					auto body = QJsonObject();
					body.insert(QStringLiteral("id"), id);
					Brain::Instance().post(
						QStringLiteral("/api/style/remove"),
						body,
						crl::guard(controller, [=](ApiResult result) {
							Toast(controller, result, U("Убрано."));
							if (result.ok) {
								reopen();
							}
						}),
						kLongRequest);
					close();
				},
				.confirmText = U("Убрать"),
			}));
		});
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- Telegram

void FillTelegramBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject state) {
	box->setTitle(rpl::single(U("Telegram мозга")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	const auto tg = state.value(QStringLiteral("tg")).toObject();
	const auto mode = tg.value(QStringLiteral("state")).toString();
	const auto me = tg.value(QStringLiteral("me")).toObject();
	const auto error = tg.value(QStringLiteral("error")).toString();
	const auto reopen = [=](ApiResult result) {
		if (!result.ok) {
			controller->showToast(result.error);
			return;
		}
		box->closeBox();
		ShowTelegramBox(controller);
	};
	const auto note = [&](const QString &text) {
		box->addRow(object_ptr<Ui::FlatLabel>(
			box,
			rpl::single(text),
			st::boxLabel));
	};
	note(U("У мозга своя сессия Telegram: он читает чаты и готовит ответы "
		"отдельно от этого клиента, поэтому войти нужно и здесь."));
	const auto post = [=](const QString &path, QJsonObject body) {
		Brain::Instance().post(
			path,
			body,
			crl::guard(controller, reopen),
			kLongRequest);
	};
	if (mode == QStringLiteral("ready")) {
		note(U("Подключено: ") + me.value(QStringLiteral("name")).toString()
			+ (me.value(QStringLiteral("username")).toString().isEmpty()
				? QString()
				: U(" (@") + me.value(QStringLiteral("username")).toString()
					+ U(")")));
		box->addLeftButton(rpl::single(U("Выйти из аккаунта")), [=] {
			controller->show(Ui::MakeConfirmBox({
				.text = U("Выйти из аккаунта в мозге? Входить придётся заново."),
				.confirmed = [=](Fn<void()> &&close) {
					post(QStringLiteral("/api/tg/logout"), QJsonObject());
					close();
				},
				.confirmText = U("Выйти"),
			}));
		});
	} else if (mode == QStringLiteral("no_creds")) {
		note(error.isEmpty()
			? U("Нужны api_id и api_hash с my.telegram.org.")
			: error);
		const auto id = AddField(layout, U("api_id"));
		const auto hash = AddSecretField(layout, U("api_hash"));
		box->addButton(rpl::single(U("Сохранить и подключить")), [=] {
			auto body = QJsonObject();
			body.insert(QStringLiteral("tg_api_id"), id->getLastText().trimmed());
			body.insert(
				QStringLiteral("tg_api_hash"),
				hash->getLastText().trimmed());
			Brain::Instance().post(
				QStringLiteral("/api/settings"),
				body,
				crl::guard(controller, [=](ApiResult saved) {
					if (!saved.ok) {
						controller->showToast(saved.error);
						return;
					}
					post(QStringLiteral("/api/tg/start"), QJsonObject());
				}));
		});
	} else if (mode == QStringLiteral("need_phone")) {
		note(U("Введите номер телефона от Telegram: придёт код для входа."));
		const auto phone = AddField(
			layout,
			U("Телефон, например +380…"),
			tg.value(QStringLiteral("phone")).toString());
		box->addButton(rpl::single(U("Получить код")), [=] {
			auto body = QJsonObject();
			body.insert(QStringLiteral("phone"), phone->getLastText().trimmed());
			post(QStringLiteral("/api/tg/code"), body);
		});
	} else if (mode == QStringLiteral("need_code")) {
		note(U("Код отправлен в Telegram (в чат «Telegram» на телефоне). "
			"Никому его не пересылайте: если код окажется в чужом чате, "
			"Telegram заблокирует вход."));
		const auto code = AddField(layout, U("Код"));
		box->addButton(rpl::single(U("Войти")), [=] {
			auto body = QJsonObject();
			body.insert(QStringLiteral("code"), code->getLastText().trimmed());
			post(QStringLiteral("/api/tg/signin"), body);
		});
		box->addLeftButton(rpl::single(U("Другой номер")), [=] {
			post(QStringLiteral("/api/tg/start"), QJsonObject());
		});
	} else if (mode == QStringLiteral("need_password")) {
		note(U("У аккаунта включена двухэтапная проверка: введите облачный пароль."));
		const auto password = AddSecretField(layout, U("Облачный пароль"));
		box->addButton(rpl::single(U("Войти")), [=] {
			auto body = QJsonObject();
			body.insert(QStringLiteral("password"), password->getLastText());
			post(QStringLiteral("/api/tg/password"), body);
		});
	} else if (mode == QStringLiteral("error")) {
		note(error);
		box->addButton(rpl::single(U("Попробовать снова")), [=] {
			post(QStringLiteral("/api/tg/start"), QJsonObject());
		});
	} else {
		note(U("Подключаюсь к Telegram… Откройте это окно ещё раз через минуту."));
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- data

void SaveBackup(
		not_null<Window::SessionController*> controller,
		bool full) {
	const auto name = U("Yukogram — копия %1%2.zip").arg(
		QDateTime::currentDateTime().toString(QStringLiteral("dd.MM.yyyy")),
		full ? U(" (полная)") : QString());
	FileDialog::GetWritePath(
		controller->widget().get(),
		U("Куда сохранить копию"),
		U("Zip (*.zip)"),
		name,
		crl::guard(controller, [=](QString &&path) {
			controller->showToast(U("Собираю копию…"));
			Brain::Instance().download(
				QStringLiteral("/api/backup?full=%1").arg(full ? 1 : 0),
				crl::guard(controller, [=](
						bool ok,
						QString error,
						QByteArray data) {
					if (!ok) {
						controller->showToast(error);
						return;
					}
					auto file = QFile(path);
					if (!file.open(QIODevice::WriteOnly)
						|| file.write(data) != data.size()) {
						controller->showToast(U("Не получилось записать файл."));
						return;
					}
					controller->showToast(U("Копия сохранена."));
				}));
		}));
}

void RestoreBackup(not_null<Window::SessionController*> controller) {
	controller->show(Ui::MakeConfirmBox({
		.text = U("Загрузить данные из файла? Текущие стиль и настройки "
			"будут заменены (перед этим мозг сам сохранит копию)."),
		.confirmed = [=](Fn<void()> &&close) {
			close();
			FileDialog::GetOpenPath(
				controller->widget().get(),
				U("Файл копии Yukogram"),
				U("Zip (*.zip)"),
				crl::guard(controller, [=](FileDialog::OpenResult &&result) {
					if (result.paths.isEmpty()) {
						return;
					}
					auto file = QFile(result.paths.front());
					if (!file.open(QIODevice::ReadOnly)
						|| file.size() > kMaxUpload) {
						controller->showToast(U("Не получилось открыть файл."));
						return;
					}
					auto bytes = std::make_shared<QByteArray>(file.readAll());
					controller->showToast(U("Загружаю…"));
					Brain::Instance().upload(
						QStringLiteral("/api/restore"),
						QFileInfo(file).fileName(),
						bytes,
						crl::guard(controller, [=](ApiResult done) {
							Toast(
								controller,
								done,
								U("Данные загружены. Перезапустите Yukogram."));
						}));
				}));
		},
		.confirmText = U("Загрузить"),
	}));
}

[[nodiscard]] QString SpeechText(const QJsonObject &stt) {
	if (stt.value(QStringLiteral("installed")).toBool()) {
		return U("установлено");
	} else if (stt.value(QStringLiteral("installing")).toBool()) {
		const auto total = stt.value(QStringLiteral("total")).toDouble();
		const auto done = stt.value(QStringLiteral("done")).toDouble();
		return stt.value(QStringLiteral("stage")).toString()
			+ (total > 0
				? U(" — %1%").arg(int(done * 100. / total))
				: QString());
	}
	return U("не установлено (~%1 МБ)").arg(
		stt.value(QStringLiteral("size_mb")).toInt(600));
}

void FillDataBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject state) {
	box->setTitle(rpl::single(U("Данные и прочее")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	const auto row = [&](
			const QString &title,
			const QString &label,
			Fn<void()> callback) {
		Settings::AddButtonWithLabel(
			layout,
			rpl::single(title),
			rpl::single(label),
			st::settingsButtonNoIcon
		)->setClickedCallback(std::move(callback));
	};
	Ui::AddSubsectionTitle(layout, rpl::single(U("Копии")));
	row(U("Сохранить копию: стиль и настройки"), U("zip"), [=] {
		SaveBackup(controller, false);
	});
	row(U("Сохранить полную копию"), U("с чатами и архивом"), [=] {
		SaveBackup(controller, true);
	});
	row(U("Загрузить данные из файла"), U("восстановить"), [=] {
		RestoreBackup(controller);
	});
	row(U("Выгрузить выученные чаты"), U("в «Загрузки»"), [=] {
		controller->showToast(U("Собираю выгрузку…"));
		Brain::Instance().post(
			QStringLiteral("/api/export/chats"),
			QJsonObject(),
			crl::guard(controller, [=](ApiResult result) {
				if (!result.ok) {
					controller->showToast(result.error);
					return;
				}
				controller->showToast(U("Готово: %1 чатов, %2 сообщений"
				).arg(
					QString::number(result.object
						.value(QStringLiteral("chats")).toInt()),
					QString::number(result.object
						.value(QStringLiteral("messages")).toInt())));
			}),
			kLongRequest);
	});
	row(U("Открыть папку с данными"), QString(), [=] {
		Brain::Instance().post(
			QStringLiteral("/api/data/open"),
			QJsonObject(),
			crl::guard(controller, [=](ApiResult result) {
				if (!result.ok) {
					controller->showToast(result.error);
				}
			}));
	});
	Ui::AddSkip(layout);
	Ui::AddSubsectionTitle(layout, rpl::single(U("Голосовые")));
	const auto stt = state.value(QStringLiteral("stt")).toObject();
	row(U("Распознавание речи на этом компьютере"), SpeechText(stt), [=] {
		const auto installing = stt.value(QStringLiteral("installing")).toBool();
		if (stt.value(QStringLiteral("installed")).toBool()) {
			controller->showToast(U("Уже установлено."));
			return;
		}
		Brain::Instance().post(
			installing
				? QStringLiteral("/api/stt/cancel")
				: QStringLiteral("/api/stt/install"),
			QJsonObject(),
			crl::guard(controller, [=](ApiResult result) {
				Toast(
					controller,
					result,
					installing ? U("Отменено.") : U("Ставлю, это идёт в фоне."));
			}),
			kLongRequest);
	});
	Ui::AddSkip(layout);
	Ui::AddSubsectionTitle(layout, rpl::single(U("О программе")));
	row(U("Что нового и справка"), state.value(QStringLiteral("version"))
		.toString(), [=] {
		Brain::Instance().get(
			QStringLiteral("/api/changelog"),
			crl::guard(controller, [=](ApiResult result) {
				if (!result.ok) {
					controller->showToast(result.error);
					return;
				}
				auto lines = QStringList();
				lines.push_back(U("Коротко о главном:"));
				lines.push_back(U("• Режим чата (Выкл / Подсказки / Авто) и тон "
					"ответа: меню чата → Yukogram → Режим и тон."));
				lines.push_back(U("• Кнопка ✦ у поля ввода: варианты ответа. "
					"Если в поле что-то написано, Yukogram сформулирует это "
					"вашими словами."));
				lines.push_back(U("• Когда Yukogram не отвечает сам: стоп-слова "
					"(деньги, коды, пароли), серьёзные темы, пауза, ответ не в "
					"вашем стиле."));
				lines.push_back(U("• Если что-то не так: Настройки → Yukogram → "
					"Журнал действий."));
				lines.push_back(QString());
				lines.push_back(U("История версий:"));
				for (const auto &value : result.object
						.value(QStringLiteral("versions")).toArray()) {
					const auto version = value.toObject();
					lines.push_back(QString());
					lines.push_back(U("%1 — %2 (%3)").arg(
						version.value(QStringLiteral("version")).toString(),
						version.value(QStringLiteral("title")).toString(),
						version.value(QStringLiteral("date")).toString()));
					for (const auto &item : version
							.value(QStringLiteral("items")).toArray()) {
						lines.push_back(U("• ") + item.toString());
					}
				}
				ShowText(
					controller,
					U("Справка и что нового"),
					lines.join(QLatin1Char('\n')));
			}),
			kLongRequest);
	});
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- messages

void FillRemindBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QString chatId,
		double id) {
	box->setTitle(rpl::single(U("Напомнить об этом сообщении")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	const auto options = std::vector<std::pair<int, QString>>{
		{ 15, U("Через 15 минут") },
		{ 60, U("Через час") },
		{ 180, U("Через 3 часа") },
		{ 24 * 60, U("Завтра") },
	};
	for (const auto &[minutes, label] : options) {
		Settings::AddButtonWithLabel(
			layout,
			rpl::single(label),
			rpl::single(QString()),
			st::settingsButtonNoIcon
		)->setClickedCallback([=] {
			auto body = QJsonObject();
			body.insert(QStringLiteral("id"), id);
			body.insert(QStringLiteral("minutes"), minutes);
			Brain::Instance().post(
				Brain::ApiPath(
					QStringLiteral("/api/chats/"),
					chatId,
					QStringLiteral("/remind")),
				body,
				crl::guard(controller, [=](ApiResult result) {
					Toast(controller, result, U("Напомню."));
				}),
				kLongRequest);
			box->closeBox();
		});
	}
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
}

} // namespace

void ShowPromptBox(
		not_null<Window::SessionController*> controller,
		const QString &promptId) {
	Brain::Instance().get(
		Brain::ApiPath(QStringLiteral("/api/prompts/"), promptId),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillPromptBox, result.object));
		}));
}

void DismissChat(
		not_null<Window::SessionController*> controller,
		const QString &chatId) {
	if (chatId.isEmpty()) {
		return;
	}
	Brain::Instance().post(
		Brain::ApiPath(
			QStringLiteral("/api/chats/"),
			chatId,
			QStringLiteral("/dismiss")),
		QJsonObject(),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
			}
		}));
}

void ShowSandboxBox(not_null<Window::SessionController*> controller) {
	controller->show(Box(FillSandboxBox, controller));
}

void ShowPeopleBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/people"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			if (result.object.value(QStringLiteral("loading")).toBool()) {
				controller->showToast(U("Yukogram ещё читает переписки, "
					"попробуйте через минуту."));
				return;
			}
			controller->show(Box(
				FillPeopleBox,
				controller,
				result.object.value(QStringLiteral("people")).toArray()));
		}),
		60);
}

void ShowStyleToolsBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/style"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillStyleToolsBox, controller, result.object));
		}),
		60);
}

void ShowTelegramBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/state"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillTelegramBox, controller, result.object));
		}));
}

void ShowDataBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/state"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillDataBox, controller, result.object));
		}));
}

void AddMessageExtras(
		not_null<Ui::PopupMenu*> menu,
		not_null<Window::SessionController*> controller,
		not_null<HistoryItem*> item) {
	if (!Brain::Instance().settings().enabled || !item->isRegular()) {
		return;
	}
	const auto chatId = BrainChatId(item->history()->peer->id);
	if (chatId.isEmpty()) {
		return;
	}
	const auto id = double(item->id.bare);
	if (!item->originalText().text.isEmpty()) {
		menu->addAction(
			U("Yukogram: перевести"),
			[=] {
				controller->showToast(U("Перевожу…"));
				auto body = QJsonObject();
				body.insert(QStringLiteral("id"), id);
				Brain::Instance().post(
					Brain::ApiPath(
						QStringLiteral("/api/chats/"),
						chatId,
						QStringLiteral("/translate")),
					body,
					crl::guard(controller, [=](ApiResult result) {
						if (!result.ok) {
							controller->showToast(result.error);
							return;
						}
						ShowText(
							controller,
							U("Перевод"),
							result.object.value(QStringLiteral("text"))
								.toString());
					}),
					kLongRequest);
			},
			&st::menuIconTranslate);
	}
	menu->addAction(
		U("Yukogram: напомнить"),
		[=] { controller->show(Box(FillRemindBox, controller, chatId, id)); },
		&st::menuIconSchedule);
	menu->addAction(
		U("Yukogram: убрать из сохранённой копии"),
		[=] {
			auto body = QJsonObject();
			body.insert(QStringLiteral("chat"), chatId);
			body.insert(QStringLiteral("id"), id);
			Brain::Instance().post(
				QStringLiteral("/api/archive/forget"),
				body,
				crl::guard(controller, [=](ApiResult result) {
					Toast(controller, result, U("Убрано из копии."));
				}));
		},
		&st::menuIconDelete);
}

void CheckStart(not_null<Window::SessionController*> controller) {
	// Once per start of the client; the brain may still be starting, so a
	// few tries are allowed until it answers.
	static auto done = false;
	static auto tries = 0;
	if (done || tries >= 6) {
		return;
	}
	++tries;
	Brain::Instance().get(
		QStringLiteral("/api/state"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok || done) {
				return;
			}
			done = true;
			const auto migrated = result.object
				.value(QStringLiteral("migrated")).toObject();
			if (!migrated.isEmpty()) {
				controller->showToast(U("Перенёс ваш стиль, настройки и вход в "
					"Telegram из прошлой версии ")
					+ migrated.value(QStringLiteral("from_version")).toString()
					+ U("."));
				Brain::Instance().post(
					QStringLiteral("/api/migrated/ack"),
					QJsonObject(),
					[](ApiResult) {});
			}
			const auto mode = result.object.value(QStringLiteral("tg"))
				.toObject().value(QStringLiteral("state")).toString();
			if (mode == QStringLiteral("need_phone")
				|| mode == QStringLiteral("need_code")
				|| mode == QStringLiteral("need_password")
				|| mode == QStringLiteral("no_creds")) {
				ShowTelegramBox(controller);
			}
		}));
}

} // namespace Yukogram
