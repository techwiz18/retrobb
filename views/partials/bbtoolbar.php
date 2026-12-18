<?php // Shared composer toolbar: BBCode buttons plus the emoji picker. Every composer (topic, reply, edit, DM) includes this so they cannot drift apart. ?>
<div class="bbtoolbar">
    <button type="button" data-bb="[b][/b]"><b>B</b></button>
    <button type="button" data-bb="[i][/i]"><i>i</i></button>
    <button type="button" data-bb="[url][/url]">url</button>
    <button type="button" data-bb="[quote][/quote]">quote</button>
    <button type="button" data-bb="[code][/code]">code</button>
    <?php \RetroBB\Core\View::partial('partials/emoji'); ?>
</div>
