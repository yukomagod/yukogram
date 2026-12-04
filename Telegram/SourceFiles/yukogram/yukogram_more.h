// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "base/basic_types.h"

namespace Ui {
class PopupMenu;
} // namespace Ui

namespace Window {
class SessionController;
} // namespace Window

class HistoryItem;

namespace Yukogram {

// "Проверить файл" in the menu of a message with a file: the brain downloads
// it, checks it and tells the verdict.
void AddFileCheckAction(
	not_null<Ui::PopupMenu*> menu,
	not_null<Window::SessionController*> controller,
	not_null<HistoryItem*> item);

// Statistics of the chats the brain has learned: the list and one chat.
void ShowStatsBox(not_null<Window::SessionController*> controller);

// The first learning of the style: the chats to learn from, how many
// messages of each.
void ShowLearnBox(not_null<Window::SessionController*> controller);

// The AI of the brain: how it is reached (subscription, Anthropic key, other
// provider). The keys go straight to the brain and nowhere else.
void ShowAiBox(not_null<Window::SessionController*> controller);

} // namespace Yukogram
