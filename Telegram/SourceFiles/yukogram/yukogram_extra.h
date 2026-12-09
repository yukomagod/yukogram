// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "base/basic_types.h"

#include <QtCore/QString>

class HistoryItem;

namespace Ui {
class PopupMenu;
} // namespace Ui

namespace Window {
class SessionController;
} // namespace Window

namespace Yukogram {

// "What did the AI see": the request the brain made for an answer.
void ShowPromptBox(
	not_null<Window::SessionController*> controller,
	const QString &promptId);

// "No answer needed here": the brain forgets the prepared variants.
void DismissChat(
	not_null<Window::SessionController*> controller,
	const QString &chatId);

// Try the AI on an example: what a person wrote, how Yukogram would answer.
void ShowSandboxBox(not_null<Window::SessionController*> controller);

// The people the brain knows: their cards.
void ShowPeopleBox(not_null<Window::SessionController*> controller);

// The sources of the style: add an export of a chat, remove one, say who
// the user is among the authors, edit the portrait of the style by hand.
void ShowStyleToolsBox(not_null<Window::SessionController*> controller);

// The own Telegram session of the brain: sign in, the code, the password,
// sign out.
void ShowTelegramBox(not_null<Window::SessionController*> controller);

// Data: backups, restoring, export of chats, the data folder, speech
// recognition, what is new, help.
void ShowDataBox(not_null<Window::SessionController*> controller);

// In the menu of a message: translate, remind, remove from the saved copy.
void AddMessageExtras(
	not_null<Ui::PopupMenu*> menu,
	not_null<Window::SessionController*> controller,
	not_null<HistoryItem*> item);

// Called when the first chat opens, once per start: tells that the style and
// the settings were carried over from the previous version of the brain, and
// opens the sign-in of the brain to Telegram when it has none.
void CheckStart(not_null<Window::SessionController*> controller);

} // namespace Yukogram
