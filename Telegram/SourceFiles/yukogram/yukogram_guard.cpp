// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_guard.h"

#include "core/file_utilities.h"
#include "data/data_peer.h"
#include "data/data_peer_id.h"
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
#include <QtCore/QFileInfo>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonObject>

namespace Yukogram {
namespace {

constexpr auto kLongRequest = 300;

[[nodiscard]] QString U(const char *text) {
	return QString::fromUtf8(text);
}

[[nodiscard]] QString Clip(QString text, int limit) {
	text = text.simplified();
	return (text.size() > limit)
		? text.left(limit - 1) + QChar(0x2026)
		: text;
}

[[nodiscard]] QString When(qint64 seconds) {
	return seconds
		? QDateTime::fromSecsSinceEpoch(seconds).toString(
			QStringLiteral("dd.MM.yyyy HH:mm"))
		: U("никогда");
}

[[nodiscard]] QString Size(qint64 bytes) {
	if (bytes < 1024) {
		return U("%1 Б").arg(bytes);
	} else if (bytes < 1024 * 1024) {
		return U("%1 КБ").arg(bytes / 1024);
	}
	return U("%1 МБ").arg(bytes / (1024 * 1024));
}

[[nodiscard]] QString Level(const QString &level) {
	if (level == QStringLiteral("danger")
		|| level == QStringLiteral("virus")
		|| level == QStringLiteral("malware")) {
		return U("⛔ Опасно");
	} else if (level == QStringLiteral("warn")
		|| level == QStringLiteral("suspicious")) {
		return U("⚠ Подозрительно");
	} else if (level == QStringLiteral("safe")
		|| level == QStringLiteral("clean")
		|| level == QStringLiteral("ok")) {
		return U("✓ Безопасно");
	} else if (level == QStringLiteral("info")) {
		return U("ⓘ К сведению");
	}
	return level;
}

void Toast(
		not_null<Window::SessionController*> controller,
		const ApiResult &result,
		const QString &done) {
	controller->showToast(result.ok ? done : result.error);
}

// ---------------------------------------------------------------- report

[[nodiscard]] QString ReportText(const QJsonObject &report) {
	auto lines = QStringList();
	const auto title = report.value(QStringLiteral("title")).toString();
	const auto head = Level(report.value(QStringLiteral("status")).toString());
	lines.push_back(title.isEmpty() ? head : head + U(" — ") + title);
	const auto name = report.value(QStringLiteral("name")).toString();
	if (!name.isEmpty()) {
		lines.push_back(U("Файл: ") + Clip(name, 120));
	}
	const auto about = report.value(QStringLiteral("kind_about")).toString();
	if (!about.isEmpty()) {
		lines.push_back(about);
	}
	const auto score = report.value(QStringLiteral("score"));
	if (score.isDouble()) {
		lines.push_back(U("Оценка риска: %1").arg(int(score.toDouble())));
	}
	const auto mark = report.value(QStringLiteral("mark")).toString();
	if (mark == QStringLiteral("bad")) {
		lines.push_back(U("Ваша отметка: «это вирус»"));
	} else if (mark == QStringLiteral("safe")) {
		lines.push_back(U("Ваша отметка: «ложная тревога»"));
	}
	const auto reasons = report.value(QStringLiteral("reasons")).toArray();
	if (!reasons.isEmpty()) {
		lines.push_back(QString());
		lines.push_back(U("Почему так:"));
		for (const auto &reason : reasons) {
			const auto text = reason.isString()
				? reason.toString()
				: reason.toObject().value(QStringLiteral("text")).toString();
			if (!text.isEmpty()) {
				lines.push_back(QString::fromUtf8("• ") + Clip(text, 300));
			}
		}
	}
	const auto engines = report.value(QStringLiteral("engines")).toArray();
	if (!engines.isEmpty()) {
		lines.push_back(QString());
		lines.push_back(U("Движки:"));
		for (const auto &value : engines) {
			const auto engine = value.toObject();
			const auto detail = engine.value(QStringLiteral("name")).toString()
				+ engine.value(QStringLiteral("detail")).toString();
			lines.push_back(U("   %1: %2 %3").arg(
				engine.value(QStringLiteral("title")).toString(),
				Level(engine.value(QStringLiteral("status")).toString()),
				Clip(detail, 120)));
		}
	}
	const auto origin = report.value(QStringLiteral("origin")).toArray();
	if (!origin.isEmpty()) {
		lines.push_back(QString());
		lines.push_back(U("Откуда:"));
		for (const auto &value : origin) {
			const auto row = value.toObject();
			lines.push_back(U("   %1: %2").arg(
				row.value(QStringLiteral("label")).toString(),
				Clip(row.value(QStringLiteral("value")).toString(), 200)));
		}
	}
	const auto ai = report.value(QStringLiteral("ai")).toString();
	if (!ai.isEmpty()) {
		lines.push_back(QString());
		lines.push_back(U("Разбор ИИ:"));
		lines.push_back(ai);
	}
	return lines.join(QLatin1Char('\n'));
}

void FillReportBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject report) {
	box->setTitle(rpl::single(U("Проверка файла")));
	box->setWidth(kBoxWidth);
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(ReportText(report)),
		st::boxLabel));
	const auto key = report.value(QStringLiteral("key")).toString();
	const auto mark = report.value(QStringLiteral("mark")).toString();
	if (!key.isEmpty()) {
		const auto refresh = [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			box->closeBox();
			ShowFileReport(controller, result.object);
		};
		box->addButton(rpl::single(U("Разбор ИИ")), [=] {
			controller->showToast(U("ИИ разбирает файл…"));
			auto body = QJsonObject();
			body.insert(QStringLiteral("key"), key);
			Brain::Instance().post(
				QStringLiteral("/api/filecheck/explain"),
				body,
				crl::guard(controller, [=](ApiResult result) {
					if (!result.ok) {
						controller->showToast(result.error);
						return;
					}
					Brain::Instance().get(
						QStringLiteral("/api/filecheck/get?key=")
							+ QString::fromLatin1(
								QUrl::toPercentEncoding(key)),
						crl::guard(controller, refresh));
				}),
				kLongRequest);
		});
		const auto setMark = [=](const QString &value) {
			auto body = QJsonObject();
			body.insert(QStringLiteral("key"), key);
			body.insert(QStringLiteral("mark"), value);
			Brain::Instance().post(
				QStringLiteral("/api/filecheck/mark"),
				body,
				crl::guard(controller, refresh),
				kLongRequest);
		};
		if (mark != QStringLiteral("bad")) {
			box->addLeftButton(rpl::single(U("Это вирус")), [=] {
				setMark(QStringLiteral("bad"));
			});
		}
		if (mark != QStringLiteral("safe")) {
			box->addLeftButton(rpl::single(U("Ложная тревога")), [=] {
				setMark(QStringLiteral("safe"));
			});
		}
		if (!mark.isEmpty()) {
			box->addLeftButton(rpl::single(U("Снять отметку")), [=] {
				setMark(QString());
			});
		}
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

void CheckPath(
		not_null<Window::SessionController*> controller,
		const QString &path) {
	controller->showToast(U("Проверяю файл…"));
	auto body = QJsonObject();
	body.insert(QStringLiteral("path"), path);
	Brain::Instance().post(
		QStringLiteral("/api/filecheck/path"),
		body,
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			ShowFileReport(controller, result.object);
		}),
		kLongRequest);
}

// ---------------------------------------------------------------- downloads

void FillDownloadsBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject data) {
	box->setTitle(rpl::single(U("Недавние загрузки")));
	box->setWidth(kBoxWidth);
	const auto layout = box->verticalLayout();
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Папка: ")
			+ data.value(QStringLiteral("folder")).toString()
			+ U("\nНажмите на файл, чтобы проверить его.")),
		st::boxDividerLabel));
	const auto items = data.value(QStringLiteral("items")).toArray();
	if (items.isEmpty()) {
		box->addRow(object_ptr<Ui::FlatLabel>(
			box,
			rpl::single(U("В папке пока нет файлов.")),
			st::boxLabel));
	}
	for (const auto &value : items) {
		const auto item = value.toObject();
		const auto path = item.value(QStringLiteral("path")).toString();
		const auto host = item.value(QStringLiteral("host")).toString();
		auto label = Size(qint64(item.value(QStringLiteral("size")).toDouble()));
		if (!host.isEmpty()) {
			label += U(" · ") + host;
		}
		if (item.value(QStringLiteral("risky")).toBool()) {
			label += U(" · ⚠");
		}
		Settings::AddButtonWithLabel(
			layout,
			rpl::single(Clip(item.value(QStringLiteral("name")).toString(), 60)),
			rpl::single(label),
			st::settingsButtonNoIcon
		)->setClickedCallback([=] {
			box->closeBox();
			CheckPath(controller, path);
		});
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- analyzer

[[nodiscard]] QString AnalyzerText(const QJsonObject &data) {
	auto lines = QStringList();
	const auto counts = data.value(QStringLiteral("counts")).toObject();
	lines.push_back(U("Знаю: образцов вирусов %1, адресов серверов %2, "
		"вредных ссылок %3.").arg(
		QString::number(counts.value(QStringLiteral("samples")).toInt()),
		QString::number(counts.value(QStringLiteral("servers")).toInt()),
		QString::number(counts.value(QStringLiteral("links")).toInt())));
	lines.push_back(U("Выучено файлов: %1, ваших отметок: %2, "
		"доверие к людям: %3.").arg(
		QString::number(counts.value(QStringLiteral("learned")).toInt()),
		QString::number(counts.value(QStringLiteral("marks")).toInt()),
		QString::number(counts.value(QStringLiteral("rep")).toInt())));
	lines.push_back(U("Базы abuse.ch: %1").arg(
		data.value(QStringLiteral("feeds_on")).toBool()
			? U("обновляются сами") : U("обновление выключено")));
	const auto last = qint64(data.value(QStringLiteral("last_sync")).toDouble());
	lines.push_back(U("Последнее обновление: ") + When(last));
	if (!data.value(QStringLiteral("has_key")).toBool()) {
		lines.push_back(U("Нужен бесплатный ключ abuse.ch: получите его на "
			"auth.abuse.ch и вставьте в настройки мозга."));
	}
	const auto learned = data.value(QStringLiteral("learned")).toArray();
	if (!learned.isEmpty()) {
		lines.push_back(QString());
		lines.push_back(U("Чему научился (последнее):"));
		for (const auto &value : learned) {
			const auto row = value.toObject();
			lines.push_back(U("   %1  %2 %3").arg(
				When(qint64(row.value(QStringLiteral("t")).toDouble())),
				Clip(row.value(QStringLiteral("name")).toString(), 60),
				row.value(QStringLiteral("family")).toString()));
		}
	}
	const auto reps = data.value(QStringLiteral("rep")).toArray();
	if (!reps.isEmpty()) {
		lines.push_back(QString());
		lines.push_back(U("Ваше доверие:"));
		for (const auto &value : reps) {
			const auto row = value.toObject();
			lines.push_back(U("   %1 %2").arg(
				(row.value(QStringLiteral("value")).toInt() > 0)
					? QString::fromUtf8("＋ доверяю")
					: QString::fromUtf8("− не доверяю"),
				Clip(row.value(QStringLiteral("name")).toString(), 60)));
		}
	}
	return lines.join(QLatin1Char('\n'));
}

void FillAnalyzerBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject data) {
	box->setTitle(rpl::single(U("Анализатор файлов: чему научился")));
	box->setWidth(kBoxWidth);
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(AnalyzerText(data)),
		st::boxLabel));
	const auto reopen = [=](ApiResult result) {
		if (!result.ok) {
			controller->showToast(result.error);
			return;
		}
		const auto skipped = result.object.value(QStringLiteral("skipped"))
			.toString();
		if (!skipped.isEmpty()) {
			controller->showToast(skipped);
		}
		box->closeBox();
		ShowAnalyzerBox(controller);
	};
	box->addButton(rpl::single(U("Обновить базы")), [=] {
		controller->showToast(U("Обновляю базы…"));
		Brain::Instance().post(
			QStringLiteral("/api/learn/sync"),
			QJsonObject(),
			crl::guard(controller, reopen),
			kLongRequest);
	});
	const auto learned = data.value(QStringLiteral("learned")).toArray();
	if (!learned.isEmpty()) {
		box->addLeftButton(rpl::single(U("Забыть последний файл")), [=] {
			auto body = QJsonObject();
			body.insert(
				QStringLiteral("key"),
				learned.at(0).toObject().value(QStringLiteral("key")));
			Brain::Instance().post(
				QStringLiteral("/api/learn/forget"),
				body,
				crl::guard(controller, reopen),
				kLongRequest);
		});
	}
	box->addLeftButton(rpl::single(U("Сбросить обучение")), [=] {
		controller->show(Ui::MakeConfirmBox({
			.text = U("Сбросить всё выученное, отметки и счёт по приметам? "
				"Свежие базы и доверие к людям останутся."),
			.confirmed = [=](Fn<void()> &&close) {
				Brain::Instance().post(
					QStringLiteral("/api/learn/reset"),
					QJsonObject(),
					crl::guard(controller, reopen),
					kLongRequest);
				close();
			},
			.confirmText = U("Сбросить"),
		}));
	});
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- links

void FillLinkResultBox(
		not_null<Ui::GenericBox*> box,
		QString url,
		QJsonObject verdict) {
	box->setTitle(rpl::single(U("Проверка ссылки")));
	box->setWidth(kBoxWidth);
	auto lines = QStringList();
	lines.push_back(Clip(url, 200));
	const auto level = verdict.value(QStringLiteral("level")).toString();
	lines.push_back(level.isEmpty()
		? U("Подозрительного не нашёл (или это не веб-ссылка).")
		: Level(level));
	const auto why = verdict.value(QStringLiteral("why")).toString();
	if (!why.isEmpty()) {
		lines.push_back(why);
	}
	const auto host = verdict.value(QStringLiteral("host")).toString();
	if (!host.isEmpty()) {
		lines.push_back(U("Сайт: ") + host);
	}
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(lines.join(QLatin1Char('\n'))),
		st::boxLabel));
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

void CheckLink(
		not_null<Window::SessionController*> controller,
		const QString &url,
		const QString &shown) {
	auto body = QJsonObject();
	body.insert(QStringLiteral("url"), url);
	body.insert(QStringLiteral("shown"), shown);
	Brain::Instance().post(
		QStringLiteral("/api/protect/link"),
		body,
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillLinkResultBox, url, result.object));
		}));
}

void FillLinkBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QString url) {
	box->setTitle(rpl::single(U("Проверить ссылку")));
	box->setWidth(kBoxWidth);
	const auto address = box->addRow(object_ptr<Ui::InputField>(
		box,
		st::defaultInputField,
		rpl::single(U("Адрес ссылки")),
		url));
	const auto shown = box->addRow(object_ptr<Ui::InputField>(
		box,
		st::defaultInputField,
		rpl::single(U("Что написано вместо адреса (необязательно)")),
		QString()));
	box->setFocusCallback([=] { address->setFocusFast(); });
	box->addButton(rpl::single(U("Проверить")), [=] {
		const auto text = address->getLastText().trimmed();
		if (text.isEmpty()) {
			address->showError();
			return;
		}
		const auto label = shown->getLastText().trimmed();
		box->closeBox();
		CheckLink(controller, text, label);
	});
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- trust

void FillTrustBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QString entity,
		QString kind,
		QString name) {
	box->setTitle(rpl::single(U("Доверие: ") + Clip(name, 40)));
	box->setWidth(kBoxWidth);
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Файлы и сообщения этого человека проверяются с "
			"учётом вашего доверия. Метка действует сразу.")),
		st::boxLabel));
	const auto set = [=](int value, const QString &done) {
		auto body = QJsonObject();
		body.insert(QStringLiteral("entity"), entity);
		body.insert(QStringLiteral("kind"), kind);
		body.insert(QStringLiteral("name"), name);
		body.insert(QStringLiteral("value"), value);
		Brain::Instance().post(
			QStringLiteral("/api/rep"),
			body,
			crl::guard(controller, [=](ApiResult result) {
				Toast(controller, result, done);
			}),
			kLongRequest);
		box->closeBox();
	};
	box->addButton(rpl::single(U("Доверяю")), [=] {
		set(1, U("Помечено: доверяю."));
	});
	box->addLeftButton(rpl::single(U("Не доверяю")), [=] {
		set(-1, U("Помечено: не доверяю."));
	});
	box->addLeftButton(rpl::single(U("Снять метку")), [=] {
		set(0, U("Метка снята."));
	});
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
}

} // namespace

void ShowFileReport(
		not_null<Window::SessionController*> controller,
		QJsonObject report) {
	controller->show(Box(FillReportBox, controller, std::move(report)));
}

void CheckFileFromDisk(not_null<Window::SessionController*> controller) {
	FileDialog::GetOpenPath(
		controller->widget().get(),
		U("Какой файл проверить?"),
		QString(),
		crl::guard(controller, [=](FileDialog::OpenResult &&result) {
			if (result.paths.isEmpty()) {
				return;
			}
			CheckPath(controller, result.paths.front());
		}));
}

void ShowDownloadsBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/filecheck/downloads"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillDownloadsBox, controller, result.object));
		}),
		kLongRequest);
}

void ShowAnalyzerBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/learn"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(FillAnalyzerBox, controller, result.object));
		}),
		kLongRequest);
}

void ShowLinkCheckBox(
		not_null<Window::SessionController*> controller,
		const QString &url) {
	controller->show(Box(FillLinkBox, controller, url));
}

void ShowTrustBox(
		not_null<Window::SessionController*> controller,
		not_null<PeerData*> peer) {
	const auto user = peer->isUser();
	const auto bare = user
		? peerToUser(peer->id).bare
		: peerToChannel(peer->id).bare;
	if (!user && !peer->isChannel()) {
		controller->showToast(U("Доверие можно задать только людям и каналам."));
		return;
	}
	controller->show(Box(
		FillTrustBox,
		controller,
		QStringLiteral("%1:%2").arg(user ? 'u' : 'c').arg(QString::number(bare)),
		user ? QStringLiteral("user") : QStringLiteral("channel"),
		peer->name()));
}

void AddScamActions(
		not_null<Ui::PopupMenu*> menu,
		not_null<Window::SessionController*> controller,
		not_null<HistoryItem*> item) {
	if (!Brain::Instance().settings().enabled
		|| !item->isRegular()
		|| item->out()) {
		return;
	}
	const auto peer = item->history()->peer;
	const auto chatId = BrainChatId(peer->id);
	if (chatId.isEmpty() || !(peer->isUser() || peer->isChat() || peer->isMegagroup())) {
		return;
	}
	const auto id = double(item->id.bare);
	const auto body = [=] {
		auto result = QJsonObject();
		result.insert(QStringLiteral("cid"), chatId);
		result.insert(QStringLiteral("mid"), id);
		return result;
	};
	menu->addAction(
		U("Yukogram: это не развод"),
		[=] {
			Brain::Instance().post(
				QStringLiteral("/api/protect/dismiss"),
				body(),
				crl::guard(controller, [=](ApiResult result) {
					Toast(controller, result, U("Понял: плашка убрана."));
				}));
		},
		&st::menuIconSettings);
	menu->addAction(
		U("Yukogram: заблокировать и пожаловаться"),
		[=] {
			controller->show(Ui::MakeConfirmBox({
				.text = U("Заблокировать отправителя этого сообщения и "
					"пожаловаться на спам?"),
				.confirmed = [=](Fn<void()> &&close) {
					Brain::Instance().post(
						QStringLiteral("/api/protect/block"),
						body(),
						crl::guard(controller, [=](ApiResult result) {
							Toast(controller, result, U("Готово."));
						}),
						kLongRequest);
					close();
				},
				.confirmText = U("Заблокировать"),
			}));
		},
		&st::menuIconBlock);
}

void AddLinkCheckAction(
		not_null<Ui::PopupMenu*> menu,
		not_null<Window::SessionController*> controller,
		const ClickHandlerPtr &link) {
	if (!link || !Brain::Instance().settings().enabled) {
		return;
	}
	const auto url = link->dragText();
	if (url.isEmpty()
		|| !(url.contains(QLatin1Char('.')) || url.contains(QLatin1Char('/')))) {
		return;
	}
	menu->addAction(
		U("Yukogram: проверить ссылку"),
		[=] { CheckLink(controller, url, QString()); },
		&st::menuIconSettings);
}

} // namespace Yukogram
