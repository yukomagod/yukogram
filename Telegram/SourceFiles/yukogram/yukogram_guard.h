// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "base/basic_types.h"
#include "ui/click_handler.h"

#include <QtCore/QJsonObject>
#include <QtCore/QString>

class HistoryItem;
class PeerData;

namespace Ui {
class PopupMenu;
} // namespace Ui

namespace Window {
class SessionController;
} // namespace Window

namespace Yukogram {

// The verdict on a file: the level, the reasons, where it came from, the
// engines. Buttons: the AI explanation, "it is a virus" / "false alarm".
void ShowFileReport(
	not_null<Window::SessionController*> controller,
	QJsonObject report);

// Check a file that lies on this computer (a dialog to pick it).
void CheckFileFromDisk(not_null<Window::SessionController*> controller);

// The recent files of the Downloads folder: tap one to check it.
void ShowDownloadsBox(not_null<Window::SessionController*> controller);

// What the file analyzer has learned: the bases, the learned files, who the
// user trusts; update the bases now, forget a file, reset the learning.
void ShowAnalyzerBox(not_null<Window::SessionController*> controller);

// The verdict on one link (an address typed in, or the one under the mouse).
void ShowLinkCheckBox(
	not_null<Window::SessionController*> controller,
	const QString &url = QString());

// "Trust / do not trust / forget" for the person of the chat.
void ShowTrustBox(
	not_null<Window::SessionController*> controller,
	not_null<PeerData*> peer);

// In the menu of a message: "this is not a scam", "block and report".
void AddScamActions(
	not_null<Ui::PopupMenu*> menu,
	not_null<Window::SessionController*> controller,
	not_null<HistoryItem*> item);

// In the menu of a link: the verdict of the brain on it.
void AddLinkCheckAction(
	not_null<Ui::PopupMenu*> menu,
	not_null<Window::SessionController*> controller,
	const ClickHandlerPtr &link);

} // namespace Yukogram
