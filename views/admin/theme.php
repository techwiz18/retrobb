<?php /** @var array $doc */ /** @var array $labels */ /** @var string $tagline */ /** @var string $logo */ ?>
<h1 class="maintitle">AdminCP — Theme</h1>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'theme']); ?>
<?php if (isset($_GET['saved'])): ?><div class="flash-ok">Theme saved.</div><?php endif; ?>
<?php if (isset($_GET['reset'])): ?><div class="flash-ok">Reset — shipped values are back.</div><?php endif; ?>
<?php
$skins = \RetroBB\Core\Theme::skins();
$skin = in_array($_GET['skin'] ?? '', $skins, true) ? $_GET['skin'] : 'classic';
$mode = in_array($_GET['mode'] ?? '', \RetroBB\Core\Theme::MODES, true) ? $_GET['mode'] : 'light';
$cur = $doc[$skin][$mode] ?? [];
$logoUrl = board_logo_url();
?>
<form method="post" action="<?= e(url('/admin/theme/save')) ?>" enctype="multipart/form-data" class="form" style="max-width:560px">
<?= \RetroBB\Core\Csrf::field() ?>
<input type="hidden" name="skin" value="<?= e($skin) ?>">
<input type="hidden" name="mode" value="<?= e($mode) ?>">
<p><b>Skin:</b>
  <?php foreach ($skins as $i => $sk): ?>
    <?php if ($sk === $skin): ?><b class="on"><?= e($labels[$sk]) ?></b><?php else: ?><a href="<?= e(url('/admin/theme?skin=' . $sk . '&mode=' . $mode)) ?>"><?= e($labels[$sk]) ?></a><?php endif; ?><?= $i < count($skins) - 1 ? ' · ' : '' ?>
  <?php endforeach; ?>
  &nbsp; <b>Set:</b>
  <?php foreach (['light' => 'Light', 'dark' => 'Dark'] as $mId => $mLabel): ?>
    <?php if ($mId === $mode): ?><b class="on"><?= $mLabel ?></b><?php else: ?><a href="<?= e(url('/admin/theme?skin=' . $skin . '&mode=' . $mId)) ?>"><?= $mLabel ?></a><?php endif; ?><?= $mId === 'light' ? ' · ' : '' ?>
  <?php endforeach; ?></p>
<p><small class="muted">Editing the <b><?= e($labels[$skin]) ?></b> <b><?= ucfirst($mode) ?></b> colour set. Blank = shipped colour. Values are hex (#rgb or #rrggbb) — anything else is rejected and nothing saves.</small></p>
<p>Skin labels (shown in the switcher):</p>
<?php foreach ($skins as $sk): ?>
<label style="display:inline-block;margin:0 12px 8px 0"><?= e(\RetroBB\Core\Theme::SHIPPED_LABELS[$sk]) ?><br><input name="label[<?= e($sk) ?>]" value="<?= e($labels[$sk]) ?>" maxlength="24" style="width:160px"></label>
<?php endforeach; ?>
<?php $effective = \RetroBB\Core\Theme::effectivePalette($skin, $mode); $shipped = \RetroBB\Core\Theme::shippedPalette($skin, $mode); ?>
<?php if (($low = \RetroBB\Core\Theme::lowContrast($effective)) !== []): ?>
<div class="flash-warn" role="status"><b>Low contrast.</b> These pairs are below 4.5:1 and may be hard to read (saving is not blocked):
<ul><?php foreach ($low as [$pairLabel, $ratio]): ?><li><?= e($pairLabel) ?> — <?= e(number_format($ratio, 2)) ?>:1</li><?php endforeach; ?></ul></div>
<?php endif; ?>
<p><b>Preview</b> — <?= e($labels[$skin]) ?>, <?= e($mode) ?> set, with the colours currently saved:</p>
<?= \RetroBB\Core\Theme::previewStrip($effective, $labels[$skin] . ' ' . $mode) ?>
<?php foreach (\RetroBB\Core\Theme::GROUPS as $groupName => $groupToks): ?>
<fieldset class="token-group"><legend><?= e($groupName) ?></legend>
<?php foreach ($groupToks as $tok => $tokLabel): ?>
<?php $val = (string) ($cur[$tok] ?? ''); $fid = 'in-' . $skin . '-' . $mode . '-' . $tok; ?>
<label for="<?= e($fid) ?>" title="<?= e($tok) ?>" style="display:inline-block;margin:0 10px 8px 0"><?= e($tokLabel) ?><br><input type="color" aria-hidden="true" tabindex="-1" value="<?= e($val !== '' && \RetroBB\Core\Theme::isColour($val) ? $val : '#000000') ?>" oninput="document.getElementById('<?= e($fid) ?>').value=this.value" style="width:28px;height:20px;padding:0;vertical-align:-3px">
<input id="<?= e($fid) ?>" name="tok[<?= e($skin) ?>][<?= e($mode) ?>][<?= e($tok) ?>]" value="<?= e($val) ?>" placeholder="<?= e($shipped[$tok] ?? 'shipped') ?>" size="9" style="width:80px"></label>
<?php endforeach; ?>
</fieldset>
<?php endforeach; ?>
<br><br>
<label>Tagline<br><input name="board_tagline" value="<?= e($tagline) ?>" maxlength="200" style="width:100%"></label><br><br>
<label>Site logo (PNG, JPEG or WebP — <?= e((string) round(avatar_limits()['bytes'] / 1024)) ?> KB max, <?= \RetroBB\Core\Theme::LOGO_MAX_W ?>×<?= \RetroBB\Core\Theme::LOGO_MAX_H ?>px<?= avatar_resize_available() ? '' : '; oversized uploads are rejected because PHP GD is unavailable' ?>):<br>
<?php if ($logoUrl !== ''): ?><img src="<?= e($logoUrl) ?>" alt="Current logo" style="height:22px;vertical-align:-4px"> <small class="muted"><?= e(setting('board_logo', '')) ?></small><br><?php endif; ?>
<input type="file" name="logo_file"></label><br>
<label><input type="checkbox" name="remove_logo" value="1"> Remove the uploaded logo (back to the shipped mark)</label><br><br>
<button class="btn" type="submit">Save theme</button>
</form>
<div style="max-width:560px;margin-top:14px">
  <b>Resets</b>
  <p><?php foreach ($skins as $sk): ?><form method="post" action="<?= e(url('/admin/theme/reset/' . $sk)) ?>" style="display:inline;margin:0 8px 0 0"><?= \RetroBB\Core\Csrf::field() ?><button class="linkbtn" type="submit" onclick="return confirm('Reset this skin to shipped colours and label?')">Reset <?= e($labels[$sk]) ?></button></form><?php endforeach; ?></p>
  <form method="post" action="<?= e(url('/admin/theme/reset-all')) ?>"><?= \RetroBB\Core\Csrf::field() ?><button class="btn" type="submit" onclick="return confirm('Reset everything — colours, labels, and remove the logo?')">Reset everything to shipped</button></form>
</div>
