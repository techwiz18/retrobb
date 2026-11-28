<?php
// Shared emoji picker (issue #29). The ONLY place the emoji data and panel
// markup live: included once per composer form. One array edit adjusts the set.
$GLOBALS['emoji_picker_n'] = ($GLOBALS['emoji_picker_n'] ?? 0) + 1;
$emojiPanelId = 'emoji-panel-' . (int) $GLOBALS['emoji_picker_n'];
$emojiCats = [
  'smileys' => ['label' => 'Smileys', 'items' => [
    ['😀', 'grinning face'], ['😃', 'grinning face with big eyes'], ['😄', 'grinning face with smiling eyes'],
    ['😁', 'beaming face with smiling eyes'], ['😆', 'grinning squinting face'], ['😅', 'grinning face with sweat'],
    ['🤣', 'rolling on the floor laughing'], ['😂', 'face with tears of joy'], ['🙂', 'slightly smiling face'],
    ['🙃', 'upside-down face'], ['😉', 'winking face'], ['😊', 'smiling face with smiling eyes'],
    ['😇', 'smiling face with halo'], ['🥰', 'smiling face with hearts'], ['😍', 'smiling face with heart-eyes'],
    ['🤩', 'star-struck'], ['😘', 'face blowing a kiss'], ['😗', 'kissing face'],
    ['😚', 'kissing face with closed eyes'], ['😙', 'kissing face with smiling eyes'], ['🥲', 'smiling face with tear'],
    ['😋', 'face savoring food'], ['😛', 'face with tongue'], ['😜', 'winking face with tongue'],
    ['🤪', 'zany face'], ['😝', 'squinting face with tongue'], ['🤑', 'money-mouth face'],
    ['🤗', 'smiling face with open hands'], ['🤭', 'face with hand over mouth'], ['🤫', 'shushing face'],
  ]],
  'people' => ['label' => 'People and gestures', 'items' => [
    ['👋', 'waving hand'], ['🤚', 'raised back of hand'], ['🖐', 'hand with fingers splayed'],
    ['✋', 'raised hand'], ['🖖', 'vulcan salute'], ['👌', 'OK hand'],
    ['🤌', 'pinched fingers'], ['✌️', 'victory hand'], ['🤞', 'crossed fingers'],
    ['🤟', 'love-you gesture'], ['🤘', 'sign of the horns'], ['🤙', 'call me hand'],
    ['👈', 'backhand index pointing left'], ['👉', 'backhand index pointing right'], ['👆', 'backhand index pointing up'],
    ['👇', 'backhand index pointing down'], ['👍', 'thumbs up'], ['👎', 'thumbs down'],
    ['✊', 'raised fist'], ['👊', 'oncoming fist'], ['🤛', 'left-facing fist'],
    ['🤜', 'right-facing fist'], ['👏', 'clapping hands'], ['🙌', 'raising hands'],
    ['👐', 'open hands'], ['🤲', 'palms up together'], ['🤝', 'handshake'],
    ['🙏', 'folded hands'], ['👨‍👩‍👧', 'family'], ['🧑‍💻', 'technologist'],
  ]],
  'nature' => ['label' => 'Nature', 'items' => [
    ['🐶', 'dog face'], ['🐱', 'cat face'], ['🐭', 'mouse face'],
    ['🐹', 'hamster'], ['🐰', 'rabbit face'], ['🦊', 'fox'],
    ['🐻', 'bear'], ['🐼', 'panda'], ['🐨', 'koala'],
    ['🐯', 'tiger face'], ['🦁', 'lion'], ['🐮', 'cow face'],
    ['🐷', 'pig face'], ['🐸', 'frog'], ['🐵', 'monkey face'],
    ['🐒', 'monkey'], ['🐔', 'chicken'], ['🐧', 'penguin'],
    ['🐦', 'bird'], ['🐤', 'baby chick'], ['🦆', 'duck'],
    ['🦅', 'eagle'], ['🦉', 'owl'], ['🦇', 'bat'],
    ['🐺', 'wolf'], ['🌸', 'cherry blossom'], ['🌷', 'tulip'],
    ['🌹', 'rose'], ['🍀', 'four leaf clover'], ['🍁', 'maple leaf'],
  ]],
  'food' => ['label' => 'Food and drink', 'items' => [
    ['🍎', 'red apple'], ['🍐', 'pear'], ['🍊', 'tangerine'],
    ['🍋', 'lemon'], ['🍌', 'banana'], ['🍉', 'watermelon'],
    ['🍇', 'grapes'], ['🍓', 'strawberry'], ['🫐', 'blueberries'],
    ['🍈', 'melon'], ['🍒', 'cherries'], ['🍑', 'peach'],
    ['🍍', 'pineapple'], ['🥭', 'mango'], ['🍅', 'tomato'],
    ['🍆', 'eggplant'], ['🥑', 'avocado'], ['🥦', 'broccoli'],
    ['🥒', 'cucumber'], ['🌽', 'ear of corn'], ['🥕', 'carrot'],
    ['🥪', 'sandwich'], ['🌮', 'taco'], ['🌯', 'burrito'],
    ['🥙', 'stuffed flatbread'], ['🍕', 'pizza'], ['🍔', 'hamburger'],
    ['🍟', 'french fries'], ['🌭', 'hot dog'], ['🍿', 'popcorn'],
  ]],
  'activities' => ['label' => 'Activities and symbols', 'items' => [
    ['⚽', 'soccer ball'], ['🏀', 'basketball'], ['🏈', 'american football'],
    ['⚾', 'baseball'], ['🎾', 'tennis'], ['🏐', 'volleyball'],
    ['🏉', 'rugby football'], ['🎱', 'pool 8 ball'], ['🏓', 'ping pong'],
    ['🏸', 'badminton'], ['🥅', 'goal net'], ['🏆', 'trophy'],
    ['🎖', 'military medal'], ['🏅', 'sports medal'], ['🎗', 'reminder ribbon'],
    ['🎫', 'ticket'], ['🎟', 'admission tickets'], ['🎪', 'circus tent'],
    ['🤹', 'person juggling'], ['🎭', 'performing arts'], ['🖼', 'framed picture'],
    ['🎨', 'artist palette'], ['🎰', 'slot machine'], ['🎲', 'game die'],
    ['🎯', 'bullseye'], ['🎳', 'bowling'], ['🎮', 'video game'],
    ['🕹', 'joystick'], ['❤️', 'red heart'], ['🏳️‍🌈', 'rainbow flag'],
  ]],
];
$emojiFirst = array_key_first($emojiCats);
?>
<button type="button" class="emojibtn" aria-label="Insert emoji" aria-expanded="false" aria-controls="<?= $emojiPanelId ?>">😀</button>
<div class="emoji-panel" id="<?= $emojiPanelId ?>" hidden>
  <div class="emoji-cats" role="group" aria-label="Emoji categories"><?php foreach ($emojiCats as $cid => $cat): ?><button type="button" data-emoji-cat="<?= $cid ?>" aria-pressed="<?= $cid === $emojiFirst ? 'true' : 'false' ?>"><?= e($cat['label']) ?></button><?php endforeach; ?></div>
<?php foreach ($emojiCats as $cid => $cat): ?>
  <div class="emoji-grid" data-emoji-category="<?= $cid ?>"<?= $cid === $emojiFirst ? '' : ' hidden' ?>><?php foreach ($cat['items'] as $i => $item): ?><button type="button" data-emoji="<?= e($item[0]) ?>" aria-label="<?= e($item[1]) ?>" tabindex="<?= $cid === $emojiFirst && $i === 0 ? '0' : '-1' ?>"><?= e($item[0]) ?></button><?php endforeach; ?></div>
<?php endforeach; ?>
</div>
