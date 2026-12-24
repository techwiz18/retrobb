<?php
/**
 * The HTML version of every mail the board sends; see Mail::sendMessage() for
 * the message fields. Mail clients drop stylesheets, custom properties and
 * external files, hence tables, no images, and the board's light palette
 * written into inline styles.
 *
 * @var array $m
 */
$c = \RetroBB\Core\Theme::effectivePalette(skin(), 'light');
$button = 'display:inline-block;padding:12px 22px;font-weight:bold;text-decoration:none;border-radius:4px;';
$line = 'border-top:1px solid ' . $c['border'] . ';';
$sections = $m['sections'] ?? [];
$footer = $m['footer'] ?? [];
?>
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title><?= e($m['heading']) ?></title></head>
<body style="margin:0;padding:0;background:<?= e($c['bg']) ?>;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:<?= e($c['bg']) ?>;"><tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:<?= e($c['row']) ?>;border:1px solid <?= e($c['border']) ?>;font-family:Verdana,Arial,sans-serif;font-size:14px;line-height:1.6;color:<?= e($c['text']) ?>;">
<tr><td style="padding:16px 24px;background:<?= e($c['header-bg']) ?>;color:<?= e($c['header-text']) ?>;font-size:18px;font-weight:bold;"><?= e(board_name()) ?></td></tr>
<tr><td style="padding:24px 24px 20px;">
<h1 style="margin:0 0 12px;font-size:20px;line-height:1.3;"><?= e($m['heading']) ?></h1>
<p style="margin:0;"><?= e($m['intro']) ?></p>
</td></tr>
<?php foreach ($sections as $i => $s): ?>
<?php $danger = !empty($s['danger']); ?>
<tr><td style="padding:<?= $i > 0 ? '20px' : '0' ?> 24px 24px;<?= $i > 0 ? e($line) : '' ?>">
<?php if (($s['title'] ?? '') !== ''): ?><h2 style="margin:0 0 8px;font-size:16px;"><?= e($s['title']) ?></h2><?php endif; ?>
<?php if (($s['text'] ?? '') !== '' || ($s['strong'] ?? '') !== ''): ?><p style="margin:0 0 14px;"><?= e($s['text'] ?? '') ?><?php if (($s['strong'] ?? '') !== ''): ?> <b><?= e($s['strong']) ?></b><?php endif; ?></p><?php endif; ?>
<?php if (($s['code'] ?? '') !== ''): ?><p style="margin:0;font-size:28px;font-weight:bold;letter-spacing:6px;"><?= e($s['code']) ?></p><?php endif; ?>
<?php if (($s['link'] ?? '') !== ''): ?>
<a href="<?= e($s['link']) ?>" style="<?= $button ?>background:<?= e($c[$danger ? 'danger-bg' : 'title-a']) ?>;border:2px solid <?= e($c[$danger ? 'danger-text' : 'title-a']) ?>;color:<?= e($c[$danger ? 'danger-text' : 'strong-text']) ?>;"><?= e($s['button']) ?></a>
<p style="margin:10px 0 0;font-size:12px;line-height:1.5;color:<?= e($c['muted']) ?>;word-break:break-all;">Or copy this address: <?= e($s['link']) ?></p>
<?php endif; ?>
</td></tr>
<?php endforeach; ?>
<?php if ($footer): ?>
<tr><td style="padding:16px 24px 8px;<?= e($line) ?>background:<?= e($c['sub-bg']) ?>;font-size:12px;color:<?= e($c['sub-text']) ?>;">
<?php foreach ($footer as $p): ?><p style="margin:0 0 8px;"><?= e($p) ?></p><?php endforeach; ?>
</td></tr>
<?php endif; ?>
</table>
</td></tr></table>
</body>
</html>
