/* ==========================================================================
   US Stock Tools - Shared UI, Navigation, Formatting & Data Loader
   ========================================================================== */
(function (window, document) {
  'use strict';

  var NAV_ITEMS = [
    { href: 'index.html', label: '홈', key: 'index' },
    { href: 'tax.html', label: '양도세 계산기', key: 'tax' },
    { href: 'average.html', label: '물타기 계산기', key: 'average' },
    { href: 'dividend.html', label: '배당·복리 계산기', key: 'dividend' },
    { href: 'qld-signal.html', label: '3종 ETF 시그널', key: 'qld-signal' },
    { href: 'about.html', label: '소개', key: 'about' }
  ];

  function getCurrentPageKey() {
    var path = (window.location.pathname || '').split('/').pop() || 'index.html';
    if (!path || path === '/' || path === 'index.html') return 'index';
    return path.replace(/\.html$/i, '');
  }

  function formatNumber(val, decimals) {
    var n = Number(val);
    if (!Number.isFinite(n)) return '0';
    var d = typeof decimals === 'number' ? decimals : 0;
    return n.toLocaleString('ko-KR', {
      minimumFractionDigits: d,
      maximumFractionDigits: d
    });
  }

  function formatKRW(val) {
    var n = Math.round(Number(val) || 0);
    return (n < 0 ? '-' : '') + formatNumber(Math.abs(n), 0) + '원';
  }

  function formatKoreanCompactKRW(val) {
    var n = Math.round(Number(val) || 0);
    var sign = n < 0 ? '-' : '';
    var abs = Math.abs(n);
    if (abs >= 100000000) {
      var eok = Math.floor(abs / 100000000);
      var man = Math.round((abs % 100000000) / 10000);
      if (man >= 10000) {
        return sign + formatNumber(eok + 1, 0) + '억 원';
      }
      return sign + formatNumber(eok, 0) + '억' + (man > 0 ? ' ' + formatNumber(man, 0) + '만 원' : ' 원');
    }
    if (abs >= 10000) {
      return sign + formatNumber(Math.round(abs / 10000), 0) + '만 원';
    }
    return formatKRW(n);
  }

  function formatUSD(val, decimals) {
    var n = Number(val);
    if (!Number.isFinite(n)) return '$0.00';
    var d = typeof decimals === 'number' ? decimals : 2;
    return (n < 0 ? '-$' : '$') + formatNumber(Math.abs(n), d);
  }

  function formatCurrency(val, currency, decimals) {
    if (currency === 'USD') {
      return formatUSD(val, typeof decimals === 'number' ? decimals : 2);
    }
    return formatKRW(val);
  }

  function formatPercent(val, decimals, withSign) {
    var n = Number(val);
    if (!Number.isFinite(n)) return '0.00%';
    var d = typeof decimals === 'number' ? decimals : 2;
    var sign = withSign && n > 0 ? '+' : '';
    return sign + n.toFixed(d) + '%';
  }

  function escapeHtml(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function renderHeader() {
    var header = document.getElementById('site-header');
    if (!header) return;
    var currentKey = getCurrentPageKey();

    var desktopLinks = NAV_ITEMS.map(function (item) {
      var active = item.key === currentKey;
      return (
        '<a href="' + item.href + '"' +
        (active ? ' class="active" aria-current="page"' : '') +
        '>' + item.label + '</a>'
      );
    }).join('');

    var mobileLinks = NAV_ITEMS.map(function (item) {
      var active = item.key === currentKey;
      return (
        '<a href="' + item.href + '"' +
        (active ? ' class="active" aria-current="page"' : '') +
        '>' + item.label + '</a>'
      );
    }).join('');

    header.className = 'site-header';
    header.innerHTML =
      '<div class="container header-inner">' +
        '<a class="brand" href="index.html" aria-label="서학툴즈 홈">' +
          '<img class="brand-mark" src="assets/favicon.svg" alt="" width="30" height="30">' +
          '<span>서학툴즈</span>' +
          '<span class="brand-sub">US Stock Tools</span>' +
        '</a>' +
        '<nav class="nav-links" aria-label="주요 메뉴">' + desktopLinks + '</nav>' +
        '<button type="button" class="nav-toggle" id="nav-toggle" aria-label="메뉴 열기" aria-expanded="false" aria-controls="mobile-nav">' +
          '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round">' +
            '<line x1="3" y1="6" x2="21" y2="6"></line>' +
            '<line x1="3" y1="12" x2="21" y2="12"></line>' +
            '<line x1="3" y1="18" x2="21" y2="18"></line>' +
          '</svg>' +
        '</button>' +
      '</div>' +
      '<nav class="mobile-nav" id="mobile-nav" aria-label="모바일 메뉴">' + mobileLinks + '</nav>';

    var toggleBtn = document.getElementById('nav-toggle');
    var mobileNav = document.getElementById('mobile-nav');
    if (toggleBtn && mobileNav) {
      toggleBtn.addEventListener('click', function () {
        var open = mobileNav.classList.toggle('is-open');
        toggleBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
        toggleBtn.setAttribute('aria-label', open ? '메뉴 닫기' : '메뉴 열기');
      });

      document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && mobileNav.classList.contains('is-open')) {
          mobileNav.classList.remove('is-open');
          toggleBtn.setAttribute('aria-expanded', 'false');
        }
      });

      document.addEventListener('click', function (e) {
        if (
          mobileNav.classList.contains('is-open') &&
          !mobileNav.contains(e.target) &&
          !toggleBtn.contains(e.target)
        ) {
          mobileNav.classList.remove('is-open');
          toggleBtn.setAttribute('aria-expanded', 'false');
        }
      });
    }
  }

  function renderFooter() {
    var footer = document.getElementById('site-footer');
    if (!footer) return;
    var year = new Date().getFullYear();

    footer.className = 'site-footer';
    footer.innerHTML =
      '<div class="container">' +
        '<div class="footer-grid">' +
          '<div>' +
            '<div class="footer-brand">서학툴즈 (US Stock Tools)</div>' +
            '<p class="footer-desc">한국 미국주식·ETF 투자자를 위한 무료 정적 계산기 및 시장 지표 도구 모음입니다. 모든 계산은 사용자의 브라우저에서 즉시 처리되며 개인 투자 데이터를 서버에 저장하지 않습니다.</p>' +
          '</div>' +
          '<div>' +
            '<h3 class="footer-heading">무료 투자 도구</h3>' +
            '<ul class="footer-links">' +
              '<li><a href="tax.html">해외주식 양도소득세 계산기</a></li>' +
              '<li><a href="average.html">미국주식 물타기 · 평단가 계산기</a></li>' +
              '<li><a href="dividend.html">미국 ETF 배당금 · 복리 계산기</a></li>' +
              '<li><a href="qld-signal.html">QLD · SCHD · SCHG 시그널 체커</a></li>' +
            '</ul>' +
          '</div>' +
          '<div>' +
            '<h3 class="footer-heading">사이트 정보 &amp; 정책</h3>' +
            '<ul class="footer-links">' +
              '<li><a href="about.html">사이트 소개 · 데이터 출처</a></li>' +
              '<li><a href="privacy.html">개인정보처리방침</a></li>' +
              '<li><a href="terms.html">이용약관 및 투자 면책 조항</a></li>' +
            '</ul>' +
          '</div>' +
        '</div>' +
        '<div class="footer-bottom">' +
          '<p class="footer-disclaimer">면책 고지: 본 사이트의 계산 결과 및 시그널 지표는 투자 참고용 정보이며, 특정 종목의 매수·매도 권유나 세무·법률 자문이 아닙니다. 실제 세금 신고 및 투자 판단에 따른 책임은 투자자 본인에게 있습니다.</p>' +
          '<div>&copy; ' + year + ' 서학툴즈 (US Stock Tools). All rights reserved.</div>' +
        '</div>' +
      '</div>';
  }

  function loadSignalData() {
    var url = 'data/signal.json?v=' + Math.floor(Date.now() / 300000);
    return fetch(url, { cache: 'no-cache' }).then(function (resp) {
      if (!resp.ok) {
        throw new Error('HTTP ' + resp.status);
      }
      return resp.json();
    });
  }

  var ALLOWED_AFFILIATE_IFRAME_HOSTS = [
    'ads-partners.coupang.com',
    'coupa.ng',
    'link.coupang.com',
    'partners.coupang.com'
  ];

  var DEFAULT_AFFILIATE_DISCLOSURE =
    '이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.';

  function parseHttpsUrl(rawUrl) {
    if (typeof rawUrl !== 'string') return null;
    var trimmed = rawUrl.trim();
    if (!trimmed) return null;
    if (typeof URL === 'function') {
      try {
        var parsed = new URL(trimmed);
        if (parsed.protocol !== 'https:' || parsed.username || parsed.password) return null;
        return { protocol: parsed.protocol, hostname: (parsed.hostname || '').toLowerCase() };
      } catch (e) {
        return null;
      }
    }
    var match = trimmed.match(/^https:\/\/([a-zA-Z0-9.-]+)(?::\d+)?(?:\/|\?|#|$)/);
    if (!match) return null;
    return { protocol: 'https:', hostname: match[1].toLowerCase() };
  }

  function isAllowedAffiliateIframeUrl(rawUrl) {
    var parsed = parseHttpsUrl(rawUrl);
    if (!parsed) return false;
    var host = (parsed.hostname || '').toLowerCase();
    return ALLOWED_AFFILIATE_IFRAME_HOSTS.indexOf(host) !== -1;
  }

  function isValidAffiliateLinkUrl(rawUrl) {
    var parsed = parseHttpsUrl(rawUrl);
    if (!parsed) return false;
    var host = (parsed.hostname || '').toLowerCase();
    return (
      ALLOWED_AFFILIATE_IFRAME_HOSTS.indexOf(host) !== -1 ||
      host === 'coupang.com' ||
      host === 'www.coupang.com' ||
      /\.coupang\.com$/.test(host)
    );
  }

  function sanitizeDimension(val, fallback) {
    if (typeof val === 'number' && Number.isFinite(val) && val > 0) {
      return String(Math.round(val));
    }
    if (typeof val === 'string') {
      var clean = val.trim();
      if (/^\d{1,4}(%|px)?$/.test(clean)) return clean;
    }
    return fallback;
  }

  function loadAffiliateData() {
    var url = 'data/affiliates.json?v=' + Math.floor(Date.now() / 300000);
    return fetch(url, { cache: 'no-cache' }).then(function (resp) {
      if (!resp.ok) {
        throw new Error('HTTP ' + resp.status);
      }
      return resp.json();
    });
  }

  function hideAffiliateSlots(slots) {
    slots.forEach(function (slot) {
      slot.innerHTML = '';
      slot.classList.add('hidden');
      slot.setAttribute('aria-hidden', 'true');
    });
  }

  function buildAffiliateHtml(config) {
    if (!config || config.enabled !== true) return '';

    var banner = config.dynamicBanner || {};
    var hasValidBanner =
      banner.enabled === true && isAllowedAffiliateIframeUrl(banner.iframeSrc);

    var rawCards = Array.isArray(config.cards) ? config.cards : [];
    var validCards = rawCards.filter(function (card) {
      return (
        card &&
        typeof card.title === 'string' &&
        card.title.trim() !== '' &&
        isValidAffiliateLinkUrl(card.url)
      );
    });

    if (!hasValidBanner && validCards.length === 0) {
      return '';
    }

    var title = (config.sectionTitle || '서학개미 추천 투자 도서 · 아이템').trim();
    var subtitle = (config.sectionSubtitle || '').trim();
    var disclosure = (config.disclosure || DEFAULT_AFFILIATE_DISCLOSURE).trim();

    var bannerHtml = '';
    if (hasValidBanner) {
      var iframeW = sanitizeDimension(banner.width, '100%');
      var iframeH = sanitizeDimension(banner.height, '140');
      var iframeTitle = (banner.title || '추천 상품').trim();
      bannerHtml =
        '<div class="affiliate-banner-wrap">' +
          '<iframe' +
            ' class="affiliate-iframe"' +
            ' src="' + escapeHtml(banner.iframeSrc.trim()) + '"' +
            ' width="' + escapeHtml(iframeW) + '"' +
            ' height="' + escapeHtml(iframeH) + '"' +
            ' title="' + escapeHtml(iframeTitle) + '"' +
            ' frameborder="0"' +
            ' scrolling="no"' +
            ' loading="lazy"' +
            ' referrerpolicy="unsafe-url"' +
            ' sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox">' +
          '</iframe>' +
        '</div>';
    }

    var cardsHtml = '';
    if (validCards.length > 0) {
      cardsHtml =
        '<div class="affiliate-card-grid">' +
          validCards.map(function (card) {
            var ctaText = (card.cta || '자세히 보기').trim();
            return (
              '<a class="affiliate-card" href="' + escapeHtml(card.url.trim()) + '" target="_blank" rel="noopener noreferrer sponsored">' +
                '<div>' +
                  (card.tag ? '<span class="affiliate-tag">' + escapeHtml(card.tag) + '</span>' : '') +
                  '<h3 class="affiliate-card-title">' + escapeHtml(card.title) + '</h3>' +
                  (card.desc ? '<p class="affiliate-card-desc">' + escapeHtml(card.desc) + '</p>' : '') +
                '</div>' +
                '<span class="affiliate-cta">' + escapeHtml(ctaText) + ' →</span>' +
              '</a>'
            );
          }).join('') +
        '</div>';
    }

    return (
      '<aside class="affiliate-box" aria-label="제휴 추천 상품">' +
        '<div class="affiliate-head">' +
          '<div>' +
            '<span class="affiliate-badge">PARTNERS · 추천 리소스</span>' +
            '<h2 class="affiliate-title">' + escapeHtml(title) + '</h2>' +
            (subtitle ? '<p class="affiliate-subtitle">' + escapeHtml(subtitle) + '</p>' : '') +
          '</div>' +
        '</div>' +
        bannerHtml +
        cardsHtml +
        '<p class="affiliate-disclosure">' + escapeHtml(disclosure) + '</p>' +
      '</aside>'
    );
  }

  function renderAffiliateSlots(configOverride) {
    var nodes = document.querySelectorAll('[data-affiliate-slot]');
    if (!nodes || nodes.length === 0) return;
    var slots = Array.prototype.slice.call(nodes);

    function applyConfig(cfg) {
      var html = buildAffiliateHtml(cfg);
      if (!html) {
        hideAffiliateSlots(slots);
        return;
      }
      slots.forEach(function (slot) {
        slot.innerHTML = html;
        slot.classList.remove('hidden');
        slot.removeAttribute('aria-hidden');
      });
    }

    if (configOverride) {
      applyConfig(configOverride);
      return;
    }

    loadAffiliateData()
      .then(applyConfig)
      .catch(function () {
        hideAffiliateSlots(slots);
      });
  }

  function getSignalBadgeClass(level) {
    if (level === 'strong_buy') return 'badge badge-strong-buy';
    if (level === 'buy') return 'badge badge-buy';
    if (level === 'watch') return 'badge badge-watch';
    return 'badge badge-neutral';
  }

  function initCommon() {
    renderHeader();
    renderFooter();
    renderAffiliateSlots();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initCommon);
  } else {
    initCommon();
  }

  window.USStockUI = {
    formatNumber: formatNumber,
    formatKRW: formatKRW,
    formatKoreanCompactKRW: formatKoreanCompactKRW,
    formatUSD: formatUSD,
    formatCurrency: formatCurrency,
    formatPercent: formatPercent,
    escapeHtml: escapeHtml,
    loadSignalData: loadSignalData,
    loadAffiliateData: loadAffiliateData,
    isAllowedAffiliateIframeUrl: isAllowedAffiliateIframeUrl,
    isValidAffiliateLinkUrl: isValidAffiliateLinkUrl,
    buildAffiliateHtml: buildAffiliateHtml,
    renderAffiliateSlots: renderAffiliateSlots,
    getSignalBadgeClass: getSignalBadgeClass
  };
})(window, document);
