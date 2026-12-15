<?php /** @var \RetroBB\Core\Page $page */ ?>
<?php if ($page->pageCount() > 1): ?>
<div class="pagination">Pages:
<?php for ($i = 1; $i <= $page->pageCount(); $i++): ?>
  <?php if ($i === $page->page()): ?><b><?= $i ?></b>
  <?php else: ?><a href="<?= e($page->urlFor($i)) ?>"><?= $i ?></a><?php endif; ?>
<?php endfor; ?>
</div>
<?php endif; ?>
