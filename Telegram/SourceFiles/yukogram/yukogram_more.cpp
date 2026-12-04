// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_more.h"

#include "data/data_document.h"
#include "data/data_media_types.h"
#include "data/data_peer.h"
#include "history/history.h"
#include "history/history_item.h"
#include "lang/lang_keys.h"
#include "settings/settings_common.h"
#include "styles/style_layers.h"
#include "styles/style_menu_icons.h"
#include "styles/style_settings.h"
#include "ui/boxes/confirm_box.h"
#include "ui/layers/generic_box.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/checkbox.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/fields/password_input.h"
#include "ui/widgets/labels.h"
#include "ui/widgets/popup_menu.h"
#include "ui/rp_widget.h"
#include "ui/wrap/padding_wrap.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_brain.h"
#include "yukogram/yukogram_chat.h"

#include <QtCore/QJsonArray>
#include <QtCore/QJsonObject>

#include <algorithm>
#include <memory>
#include <vector>

namespace Yukogram {
namespace {

constexpr auto kLongRequest = 120;

[[nodiscard]] QString U(const char *text) {
	return QString::fromUtf8(text);
}

[[nodiscard]] QString Duration(int seconds) {
	if (seconds < 0) {
		return U("—");
	} else if (seconds < 90) {
		return U("%1 с").arg(seconds);
	} else if (seconds < 5400) {
		return U("%1 мин").arg(seconds / 60);
	} else if (seconds < 172800) {
		return U("%1 ч").arg(seconds / 3600);
	}
	return U("%1 дн").arg(seconds / 86400);
}

// ---------------------------------------------------------------- files

[[nodiscard]] QString VerdictText(const QJsonObject &report) {
	auto lines = QStringList();
	const auto status = report.value(QStringLiteral("status")).toString();
	auto head = QString();
	if (status == QStringLiteral("danger")
		|| status == QStringLiteral("virus")
		|| status == QStringLiteral("malware")) {
		head = U("⛔ Опасно");
	} else if (status == QStringLiteral("warn")
		|| status == QStringLiteral("suspicious")) {
		head = U("⚠ Подозрительно");
	} else if (status == QStringLiteral("safe")
		|| status == QStringLiteral("clean")
		|| status == QStringLiteral("ok")) {
		head = U("✓ Безопасно");
	} else {
		head = status;
	}
	const auto title = report.value(QStringLiteral("title")).toString();
	lines.push_back(title.isEmpty() ? head : head + U(" — ") + title);
	const auto about = report.value(QStringLiteral("kind_about")).toString();
	if (!about.isEmpty()) {
		lines.push_back(about);
	}
	const auto score = report.value(QStringLiteral("score"));
	if (score.isDouble()) {
		lines.push_back(U("Оценка риска: %1").arg(int(score.toDouble())));
	}
	const auto reasons = report.value(QStringLiteral("reasons")).toArray();
	if (!reasons.isEmpty()) {
		lines.push_back(QString());
		for (const auto &reason : reasons) {
			auto text = reason.isString()
				? reason.toString()
				: reason.toObject().value(QStringLiteral("text")).toString();
			if (!text.isEmpty()) {
				lines.push_back(QString::fromUtf8("• ") + text);
			}
		}
	}
	return lines.join(QLatin1Char('\n'));
}

void FillVerdictBox(not_null<Ui::GenericBox*> box, QString text) {
	box->setTitle(rpl::single(U("Проверка файла")));
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(text),
		st::boxLabel));
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- stats

[[nodiscard]] QString HoursPeak(const QJsonArray &a, const QJsonArray &b) {
	auto best = -1;
	auto most = 0;
	for (auto i = 0; i != 24; ++i) {
		const auto sum = a.at(i).toInt() + b.at(i).toInt();
		if (sum > most) {
			most = sum;
			best = i;
		}
	}
	return (best < 0)
		? U("—")
		: U("%1:00–%2:00").arg(best).arg((best + 1) % 24);
}

[[nodiscard]] QString StatsText(const QJsonObject &data) {
	auto lines = QStringList();
	const auto total = data.value(QStringLiteral("total")).toInt();
	const auto mine = data.value(QStringLiteral("mine")).toInt();
	lines.push_back(U("Сообщений: %1 (ваших %2, собеседника %3)"
	).arg(total).arg(mine).arg(data.value(QStringLiteral("theirs")).toInt()));
	lines.push_back(U("Дней с перепиской: %1"
	).arg(data.value(QStringLiteral("days")).toInt()));
	const auto starts = data.value(QStringLiteral("starts")).toObject();
	lines.push_back(U("Начинали разговор: вы %1, собеседник %2"
	).arg(starts.value(QStringLiteral("me")).toInt()
	).arg(starts.value(QStringLiteral("them")).toInt()));
	const auto replyMe = data.value(QStringLiteral("reply_me"));
	const auto replyThem = data.value(QStringLiteral("reply_them"));
	lines.push_back(U("Обычно отвечаете за: %1, собеседник за: %2"
	).arg(replyMe.isDouble() ? Duration(replyMe.toInt()) : U("—")
	).arg(replyThem.isDouble() ? Duration(replyThem.toInt()) : U("—")));
	lines.push_back(U("Самое активное время: %1").arg(HoursPeak(
		data.value(QStringLiteral("hours_me")).toArray(),
		data.value(QStringLiteral("hours_them")).toArray())));
	const auto week = data.value(QStringLiteral("week")).toArray();
	if (week.size() == 7) {
		const char *days[] = {
			"пн", "вт", "ср", "чт", "пт", "сб", "вс"
		};
		auto best = 0;
		for (auto i = 1; i != 7; ++i) {
			if (week.at(i).toInt() > week.at(best).toInt()) {
				best = i;
			}
		}
		lines.push_back(U("Самый разговорчивый день недели: %1"
		).arg(U(days[best])));
	}
	const auto emoji = [&](const char *key) {
		auto list = QStringList();
		for (const auto &value : data.value(QLatin1String(key)).toArray()) {
			list.push_back(value.toString());
		}
		return list.isEmpty() ? U("—") : list.join(QString());
	};
	lines.push_back(U("Ваши эмодзи: %1").arg(emoji("emoji_me")));
	lines.push_back(U("Эмодзи собеседника: %1").arg(emoji("emoji_them")));
	const auto months = data.value(QStringLiteral("months")).toArray();
	if (!months.isEmpty()) {
		lines.push_back(QString());
		lines.push_back(U("По месяцам:"));
		for (const auto &value : months) {
			const auto pair = value.toArray();
			if (pair.size() == 2) {
				lines.push_back(U("   %1: %2"
				).arg(pair[0].toString()).arg(pair[1].toInt()));
			}
		}
	}
	return lines.join(QLatin1Char('\n'));
}

void FillStatsChatBox(
		not_null<Ui::GenericBox*> box,
		QString title,
		QJsonObject data) {
	box->setTitle(rpl::single(title));
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(StatsText(data)),
		st::boxLabel));
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

void FillStatsBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonArray chats) {
	box->setTitle(rpl::single(U("Статистика переписок")));
	const auto layout = box->verticalLayout();
	if (chats.isEmpty()) {
		box->addRow(object_ptr<Ui::FlatLabel>(
			box,
			rpl::single(U("Выученных переписок пока нет: сначала обучите "
				"стиль (Настройки → Yukogram → Обучение стилю).")),
			st::boxLabel));
	}
	for (const auto &value : chats) {
		const auto chat = value.toObject();
		const auto id = chat.value(QStringLiteral("id")).toVariant().toString();
		const auto title = chat.value(QStringLiteral("title")).toString();
		Settings::AddButtonWithLabel(
			layout,
			rpl::single(title),
			rpl::single(U("%1 сообщ., ваших %2"
			).arg(chat.value(QStringLiteral("total")).toInt()
			).arg(chat.value(QStringLiteral("mine")).toInt())),
			st::settingsButtonNoIcon
		)->setClickedCallback([=] {
			Brain::Instance().get(
				Brain::ApiPath(QStringLiteral("/api/stats/"), id),
				crl::guard(controller, [=](ApiResult result) {
					if (!result.ok) {
						controller->showToast(result.error);
						return;
					}
					controller->show(Box(
						FillStatsChatBox,
						title,
						result.object));
				}),
				kLongRequest);
		});
	}
	box->addButton(tr::lng_close(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- learn

struct Pick {
	QString id;
	Ui::Checkbox *check = nullptr;
};

void FillLearnBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonArray chats) {
	box->setTitle(rpl::single(U("Чему учиться")));
	const auto layout = box->verticalLayout();
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Отметьте чаты, по которым Yukogram выучит ваш стиль. "
			"Переписка читается только на этом компьютере.")),
		st::boxLabel));
	const auto picks = std::make_shared<std::vector<Pick>>();
	auto shown = 0;
	for (const auto &value : chats) {
		const auto chat = value.toObject();
		if (chat.value(QStringLiteral("bot")).toBool() || ++shown > 200) {
			continue;
		}
		const auto id = chat.value(QStringLiteral("id")).toVariant().toString();
		const auto title = chat.value(QStringLiteral("title")).toString();
		const auto check = layout->add(
			object_ptr<Ui::Checkbox>(
				layout,
				title.isEmpty() ? id : title,
				false,
				st::defaultBoxCheckbox),
			st::boxRowPadding);
		picks->push_back({ id, check });
	}
	Ui::AddSkip(layout);
	Ui::AddSubsectionTitle(layout, rpl::single(U("Сколько сообщений из каждого")));
	const auto group = std::make_shared<Ui::RadiobuttonGroup>(1000);
	const auto limits = std::vector<std::pair<int, QString>>{
		{ 200, U("200") },
		{ 1000, U("1000") },
		{ 5000, U("5000") },
		{ 0, U("все") },
	};
	for (const auto &[count, label] : limits) {
		layout->add(
			object_ptr<Ui::Radiobutton>(
				layout,
				group,
				count,
				label,
				st::defaultBoxCheckbox),
			st::boxRowPadding);
	}
	box->addButton(rpl::single(U("Учиться")), [=] {
		auto chosen = QJsonArray();
		for (const auto &pick : *picks) {
			if (pick.check->checked()) {
				chosen.push_back(pick.id);
			}
		}
		if (chosen.isEmpty()) {
			controller->showToast(U("Отметьте хотя бы один чат."));
			return;
		}
		auto body = QJsonObject();
		body.insert(QStringLiteral("chats"), chosen);
		body.insert(QStringLiteral("limit"), group->current());
		body.insert(QStringLiteral("only_new"), false);
		Brain::Instance().post(
			QStringLiteral("/api/style/learn"),
			body,
			crl::guard(controller, [=](ApiResult result) {
				controller->showToast(result.ok
					? U("Обучение запущено, ход виден в состоянии мозга.")
					: result.error);
			}),
			kLongRequest);
		box->closeBox();
	});
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
}

// ---------------------------------------------------------------- AI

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

void FillAiBox(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller,
		QJsonObject settings) {
	box->setTitle(rpl::single(U("ИИ мозга")));
	const auto layout = box->verticalLayout();
	const auto providers = std::vector<std::pair<QString, QString>>{
		{ QStringLiteral("claude_code"), U("Подписка Claude (Claude Code)") },
		{ QStringLiteral("anthropic"), U("Ключ API Anthropic") },
		{ QStringLiteral("openai"), U("OpenAI-совместимый сервис") },
	};
	const auto current = settings.value(
		QStringLiteral("llm_provider")).toString(QStringLiteral("claude_code"));
	auto currentIndex = 0;
	for (auto i = 0; i != int(providers.size()); ++i) {
		if (providers[i].first == current) {
			currentIndex = i;
		}
	}
	const auto group = std::make_shared<Ui::RadiobuttonGroup>(currentIndex);
	Ui::AddSubsectionTitle(layout, rpl::single(U("Как мозг ходит к ИИ")));
	for (auto i = 0; i != int(providers.size()); ++i) {
		layout->add(
			object_ptr<Ui::Radiobutton>(
				layout,
				group,
				i,
				providers[i].second,
				st::defaultBoxCheckbox),
			st::boxRowPadding);
	}
	Ui::AddSkip(layout);
	const auto hasKey = [&](const char *key) {
		return settings.value(QLatin1String(key)).toBool()
			|| !settings.value(QLatin1String(key)).toString().isEmpty();
	};
	box->addRow(object_ptr<Ui::FlatLabel>(
		box,
		rpl::single(U("Ключи хранятся только в мозге, зашифрованные. Оставьте "
			"поле пустым, чтобы не менять сохранённый ключ.")),
		st::boxDividerLabel));
	const auto anthropic = AddSecretField(
		layout,
		hasKey("anthropic_key")
			? U("Ключ Anthropic (сохранён)")
			: U("Ключ Anthropic"));
	const auto openai = AddSecretField(
		layout,
		hasKey("openai_key")
			? U("Ключ OpenAI-сервиса (сохранён)")
			: U("Ключ OpenAI-сервиса"));
	const auto base = layout->add(
		object_ptr<Ui::InputField>(
			layout,
			st::defaultInputField,
			rpl::single(U("Адрес OpenAI-сервиса (необязательно)")),
			settings.value(QStringLiteral("openai_base")).toString()),
		st::boxRowPadding);
	box->addButton(rpl::single(U("Сохранить")), [=] {
		auto body = QJsonObject();
		body.insert(
			QStringLiteral("llm_provider"),
			providers[std::clamp(group->current(), 0, 2)].first);
		if (!anthropic->getLastText().trimmed().isEmpty()) {
			body.insert(
				QStringLiteral("anthropic_key"),
				anthropic->getLastText().trimmed());
		}
		if (!openai->getLastText().trimmed().isEmpty()) {
			body.insert(
				QStringLiteral("openai_key"),
				openai->getLastText().trimmed());
		}
		body.insert(
			QStringLiteral("openai_base"),
			base->getLastText().trimmed());
		Brain::Instance().post(
			QStringLiteral("/api/settings"),
			body,
			crl::guard(controller, [=](ApiResult result) {
				if (!result.ok) {
					controller->showToast(result.error);
					return;
				}
				controller->showToast(U("Сохранено. Проверяю связь…"));
				Brain::Instance().post(
					QStringLiteral("/api/ai/check"),
					QJsonObject(),
					crl::guard(controller, [=](ApiResult check) {
						controller->showToast(check.ok
							? U("ИИ отвечает.")
							: check.error);
					}),
					kLongRequest);
			}));
		box->closeBox();
	});
	box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
}

} // namespace

void AddFileCheckAction(
		not_null<Ui::PopupMenu*> menu,
		not_null<Window::SessionController*> controller,
		not_null<HistoryItem*> item) {
	if (!Brain::Instance().settings().enabled
		|| !item->isRegular()
		|| !item->media()
		|| !item->media()->document()) {
		return;
	}
	const auto chatId = BrainChatId(item->history()->peer->id);
	if (chatId.isEmpty()) {
		return;
	}
	const auto id = int64(item->id.bare);
	menu->addAction(
		U("Yukogram: проверить файл"),
		[=] {
			controller->showToast(U("Проверяю файл…"));
			auto body = QJsonObject();
			body.insert(QStringLiteral("cid"), chatId);
			body.insert(QStringLiteral("mid"), double(id));
			body.insert(QStringLiteral("force"), false);
			Brain::Instance().post(
				QStringLiteral("/api/filecheck"),
				body,
				crl::guard(controller, [=](ApiResult result) {
					if (!result.ok) {
						controller->showToast(result.error);
						return;
					}
					controller->show(Box(
						FillVerdictBox,
						VerdictText(result.object)));
				}),
				300);
		},
		&st::menuIconSettings);
}

void ShowStatsBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/stats"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(
				FillStatsBox,
				controller,
				result.object.value(QStringLiteral("chats")).toArray()));
		}),
		kLongRequest);
}

void ShowLearnBox(not_null<Window::SessionController*> controller) {
	controller->showToast(U("Читаю список чатов…"));
	Brain::Instance().get(
		QStringLiteral("/api/chats"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(
				FillLearnBox,
				controller,
				result.object.value(QStringLiteral("chats")).toArray()));
		}),
		kLongRequest);
}

void ShowAiBox(not_null<Window::SessionController*> controller) {
	Brain::Instance().get(
		QStringLiteral("/api/state"),
		crl::guard(controller, [=](ApiResult result) {
			if (!result.ok) {
				controller->showToast(result.error);
				return;
			}
			controller->show(Box(
				FillAiBox,
				controller,
				result.object.value(QStringLiteral("settings")).toObject()));
		}));
}

} // namespace Yukogram
