<?php
declare(strict_types=1);

namespace RetroBB\Controllers\Admin;

use RetroBB\Core\Db;
use RetroBB\Core\Guard;
use RetroBB\Core\ImagePolicy;
use RetroBB\Core\ImageStore;
use RetroBB\Core\View;

/** Theme customization: tokens, labels, logo, tagline (issues #15, #110). */
class ThemeAdminController
{
    public function themePage(): void
    {
        Guard::requireSuper();
        $doc = \RetroBB\Core\Theme::parse(setting('theme_overrides', ''));
        View::render('admin/theme', [
            'doc' => is_array($doc) ? $doc : [],
            'labels' => skin_labels(),
            'tagline' => setting('board_tagline', ''),
            'logo' => setting('board_logo', ''),
            'pageTitle' => 'Theme — AdminCP',
        ]);
    }

    public function saveTheme(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/theme');
        $skins = \RetroBB\Core\Theme::skins();
        $skin = in_array((string) ($_POST['skin'] ?? ''), $skins, true) ? (string) $_POST['skin'] : 'classic';
        $mode = in_array((string) ($_POST['mode'] ?? ''), \RetroBB\Core\Theme::MODES, true) ? (string) $_POST['mode'] : 'light';
        $back = '/admin/theme?skin=' . $skin . '&mode=' . $mode;
        // Everything validates before anything writes: one bad value saves
        // nothing (issue #15 atomic saves). Unknown skin/mode/token names are
        // never read, so they can never persist. Each POSTED skin+mode section
        // is replaced by what it posts (blank = cleared); sections absent from
        // the POST keep their stored values.
        $patches = [];
        foreach ((array) ($_POST['tok'] ?? []) as $sk => $modes) {
            if (!in_array($sk, $skins, true) || !is_array($modes)) {
                continue;
            }
            foreach ($modes as $m => $toks) {
                if (!in_array($m, \RetroBB\Core\Theme::MODES, true) || !is_array($toks)) {
                    continue;
                }
                $map = [];
                foreach ($toks as $tok => $val) {
                    if (!in_array($tok, \RetroBB\Core\Theme::TOKENS, true)) {
                        continue;
                    }
                    $v = strtolower(trim((string) $val));
                    if ($v === '') {
                        continue;
                    }
                    if (!\RetroBB\Core\Theme::isColour($v)) {
                        Guard::flashThenReturn($back, '“' . $tok . '” was not saved — use hex colours like #1a3f7a.');
                    }
                    $map[$tok] = $v;
                }
                $patches[$sk][$m] = $map;
            }
        }
        $doc = \RetroBB\Core\Theme::parse(setting('theme_overrides', ''));
        $doc = is_array($doc) ? $doc : [];
        foreach ($patches as $sk => $modes) {
            foreach ($modes as $m => $map) {
                $doc[$sk][$m] = $map;
            }
        }
        $overrides = \RetroBB\Core\Settings::coerce('theme_overrides', \RetroBB\Core\Theme::encode($doc));
        if ($overrides === null) {
            Guard::flashThenReturn($back, 'The colours were not saved — a value was not a valid hex colour.');
        }
        $labels = [];
        foreach ($skins as $sk) {
            $labels['skin_label_' . $sk] = \RetroBB\Core\Settings::coerce('skin_label_' . $sk, trim((string) ($_POST['label'][$sk] ?? ''))) ?? '';
        }
        $tagline = \RetroBB\Core\Settings::coerce('board_tagline', trim((string) ($_POST['board_tagline'] ?? '')));
        // Logo validates (and stages) first too, so a bad upload aborts the
        // whole save. [null, null] = no change, [null, ''] = remove.
        [$logoErr, $logoSet] = $this->stageLogo();
        if ($logoErr !== null) {
            Guard::flashThenReturn($back, $logoErr);
        }
        $upsert = Db::pdo()->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
        $upsert->execute(['theme_overrides', $overrides]);
        foreach ($labels as $k => $v) {
            $upsert->execute([$k, $v]);
        }
        if ($tagline !== null) {
            $upsert->execute(['board_tagline', $tagline]);
        }
        if ($logoSet !== null) {
            $upsert->execute(['board_logo', $logoSet]);
        }
        redirect($back . '&saved=1');
    }

    /** Per-skin reset (issue #15): one skin's tokens go, its label ships again. */
    public function resetSkin(string $skin): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/theme');
        if (!in_array($skin, \RetroBB\Core\Theme::skins(), true)) {
            Guard::notFound('/admin/theme');
        }
        $doc = \RetroBB\Core\Theme::parse(setting('theme_overrides', ''));
        if (!is_array($doc)) {
            $doc = [];
        }
        unset($doc[$skin]);
        $upsert = Db::pdo()->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
        $upsert->execute(['theme_overrides', \RetroBB\Core\Settings::coerce('theme_overrides', \RetroBB\Core\Theme::encode($doc)) ?? '']);
        $upsert->execute(['skin_label_' . $skin, '']);
        redirect('/admin/theme?reset=' . $skin);
    }

    /** Reset-everything (issue #15): shipped tokens + labels, logo deleted. */
    public function resetAll(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/theme');
        $upsert = Db::pdo()->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
        $upsert->execute(['theme_overrides', '']);
        foreach (\RetroBB\Core\Theme::skins() as $sk) {
            $upsert->execute(['skin_label_' . $sk, '']);
        }
        ImageStore::remove(ImagePolicy::logo(), setting('board_logo', ''));
        $upsert->execute(['board_logo', '']);
        redirect('/admin/theme?reset=all');
    }

    /** Stage a masthead logo upload via the shared image module (issue #95).
     *  The policy carries the caps, allowlist and messages; the caller keeps
     *  only its remove/no-change decision and the settings write.
     * Returns [error, stored name] — [null, null] means no upload touched,
     * [null, ''] means remove the current one.
     */
    private function stageLogo(): array
    {
        if (!empty($_POST['remove_logo'])) {
            ImageStore::remove(ImagePolicy::logo(), setting('board_logo', ''));
            return [null, ''];
        }
        $f = $_FILES['logo_file'] ?? null;
        if (!is_array($f) || ($f['error'] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_OK) {
            return [null, null];
        }
        $result = ImageStore::stage($f, ImagePolicy::logo());
        if (!$result->ok) {
            return [$result->message, null];
        }
        ImageStore::remove(ImagePolicy::logo(), setting('board_logo', ''));
        return [null, $result->name];
    }
}
