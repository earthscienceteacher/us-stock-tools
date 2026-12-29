/* ==========================================================================
   US Stock Tools - Lightweight Pure SVG Charts (Zero CDN Dependencies)
   ========================================================================== */
(function (window) {
  'use strict';

  function formatAxisValue(val, currency) {
    if (currency === 'USD') {
      if (val >= 1000000) return '$' + (val / 1000000).toFixed(1) + 'M';
      if (val >= 1000) return '$' + Math.round(val / 1000) + 'K';
      return '$' + Math.round(val);
    }
    if (val >= 100000000) return (val / 100000000).toFixed(1) + '억';
    if (val >= 10000) return Math.round(val / 10000).toLocaleString('ko-KR') + '만';
    return Math.round(val).toLocaleString('ko-KR');
  }

  function renderDividendChart(containerEl, rows, options) {
    if (!containerEl || !rows || !rows.length) return;
    var opts = options || {};
    var mode = opts.mode === 'dividend' ? 'dividend' : 'assets';
    var currency = opts.currency === 'USD' ? 'USD' : 'KRW';
    var UI = window.USStockUI;

    var width = 760;
    var height = 310;
    var pad = { top: 20, right: 20, bottom: 38, left: 68 };
    var plotW = width - pad.left - pad.right;
    var plotH = height - pad.top - pad.bottom;

    var maxVal = 0;
    rows.forEach(function (r) {
      if (mode === 'assets') {
        maxVal = Math.max(maxVal, r.dripOnAsset, r.dripOffAsset, r.principal);
      } else {
        maxVal = Math.max(maxVal, r.dripOnAnnualNetDiv, r.dripOffAnnualNetDiv);
      }
    });
    if (maxVal <= 0) maxVal = 100;
    maxVal = maxVal * 1.1;

    var gridSteps = 4;
    var gridHtml = '';
    for (var g = 0; g <= gridSteps; g++) {
      var ratio = g / gridSteps;
      var y = pad.top + plotH * (1 - ratio);
      var labelVal = maxVal * ratio;
      gridHtml +=
        '<line x1="' + pad.left + '" y1="' + y.toFixed(1) + '" x2="' + (width - pad.right) + '" y2="' + y.toFixed(1) + '" stroke="#e2e8f0" stroke-width="1" />' +
        '<text x="' + (pad.left - 10) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="end" font-size="11" fill="#64748b">' +
          formatAxisValue(labelVal, currency) +
        '</text>';
    }

    var n = rows.length;
    var xTickEvery = n <= 10 ? 1 : n <= 20 ? 2 : 5;
    var xLabelsHtml = '';
    var seriesHtml = '';
    var hitZonesHtml = '';

    function xForIndex(i) {
      if (n === 1) return pad.left + plotW / 2;
      return pad.left + (plotW * i) / (n - 1);
    }

    function yForVal(v) {
      return pad.top + plotH * (1 - v / maxVal);
    }

    if (mode === 'assets') {
      var ptsOn = [];
      var ptsOff = [];
      var ptsPrincipal = [];

      rows.forEach(function (r, i) {
        var x = xForIndex(i);
        ptsOn.push(x.toFixed(1) + ',' + yForVal(r.dripOnAsset).toFixed(1));
        ptsOff.push(x.toFixed(1) + ',' + yForVal(r.dripOffAsset).toFixed(1));
        ptsPrincipal.push(x.toFixed(1) + ',' + yForVal(r.principal).toFixed(1));

        if (r.year === 1 || r.year === n || r.year % xTickEvery === 0) {
          xLabelsHtml +=
            '<text x="' + x.toFixed(1) + '" y="' + (height - 12) + '" text-anchor="middle" font-size="11" fill="#64748b">' +
              r.year + '년' +
            '</text>';
        }
      });

      var areaPath =
        'M ' + xForIndex(0).toFixed(1) + ',' + (pad.top + plotH).toFixed(1) +
        ' L ' + ptsOn.join(' L ') +
        ' L ' + xForIndex(n - 1).toFixed(1) + ',' + (pad.top + plotH).toFixed(1) + ' Z';

      seriesHtml +=
        '<path d="' + areaPath + '" fill="rgba(29, 78, 216, 0.08)" />' +
        '<polyline fill="none" stroke="#94a3b8" stroke-width="2" stroke-dasharray="5 4" points="' + ptsPrincipal.join(' ') + '" />' +
        '<polyline fill="none" stroke="#0f766e" stroke-width="2.5" points="' + ptsOff.join(' ') + '" />' +
        '<polyline fill="none" stroke="#1d4ed8" stroke-width="3" points="' + ptsOn.join(' ') + '" />';

      rows.forEach(function (r, i) {
        var x = xForIndex(i);
        var yOn = yForVal(r.dripOnAsset);
        var slotW = n === 1 ? plotW : plotW / (n - 1);
        var rectX = Math.max(pad.left, x - slotW / 2);
        var rectW = Math.min(width - pad.right - rectX, slotW);
        seriesHtml +=
          '<circle cx="' + x.toFixed(1) + '" cy="' + yOn.toFixed(1) + '" r="3.2" fill="#1d4ed8" />';
        hitZonesHtml +=
          '<rect class="chart-hit" data-idx="' + i + '" x="' + rectX.toFixed(1) + '" y="' + pad.top + '" width="' + Math.max(6, rectW).toFixed(1) + '" height="' + plotH + '" fill="transparent" style="cursor:pointer" />';
      });
    } else {
      var groupW = plotW / n;
      var barW = Math.max(4, Math.min(18, groupW * 0.36));

      rows.forEach(function (r, i) {
        var cx = pad.left + groupW * (i + 0.5);
        var yOn = yForVal(r.dripOnAnnualNetDiv);
        var yOff = yForVal(r.dripOffAnnualNetDiv);
        var baseY = pad.top + plotH;

        seriesHtml +=
          '<rect x="' + (cx - barW - 1).toFixed(1) + '" y="' + yOff.toFixed(1) + '" width="' + barW.toFixed(1) + '" height="' + Math.max(0, baseY - yOff).toFixed(1) + '" rx="2" fill="#0f766e" opacity="0.82" />' +
          '<rect x="' + (cx + 1).toFixed(1) + '" y="' + yOn.toFixed(1) + '" width="' + barW.toFixed(1) + '" height="' + Math.max(0, baseY - yOn).toFixed(1) + '" rx="2" fill="#1d4ed8" />';

        if (r.year === 1 || r.year === n || r.year % xTickEvery === 0) {
          xLabelsHtml +=
            '<text x="' + cx.toFixed(1) + '" y="' + (height - 12) + '" text-anchor="middle" font-size="11" fill="#64748b">' +
              r.year + '년' +
            '</text>';
        }

        hitZonesHtml +=
          '<rect class="chart-hit" data-idx="' + i + '" x="' + (pad.left + groupW * i).toFixed(1) + '" y="' + pad.top + '" width="' + groupW.toFixed(1) + '" height="' + plotH + '" fill="transparent" style="cursor:pointer" />';
      });
    }

    var legendHtml =
      mode === 'assets'
        ? '<div class="chart-legend">' +
            '<span class="legend-item"><span class="legend-swatch" style="background:#1d4ed8"></span>배당 재투자(DRIP ON) 총자산</span>' +
            '<span class="legend-item"><span class="legend-swatch" style="background:#0f766e"></span>재투자 미적용(DRIP OFF) 총자산</span>' +
            '<span class="legend-item"><span class="legend-swatch" style="background:#94a3b8"></span>누적 투자원금</span>' +
          '</div>'
        : '<div class="chart-legend">' +
            '<span class="legend-item"><span class="legend-swatch" style="background:#1d4ed8"></span>DRIP ON 연 세후 배당금</span>' +
            '<span class="legend-item"><span class="legend-swatch" style="background:#0f766e"></span>DRIP OFF 연 세후 배당금</span>' +
          '</div>';

    containerEl.innerHTML =
      legendHtml +
      '<svg viewBox="0 0 ' + width + ' ' + height + '" role="img" aria-label="미국 ETF 배당 및 복리 성장 차트" style="width:100%;height:auto;overflow:visible">' +
        gridHtml +
        seriesHtml +
        xLabelsHtml +
        hitZonesHtml +
      '</svg>' +
      '<div class="chart-tooltip" aria-hidden="true"></div>';

    var tooltip = containerEl.querySelector('.chart-tooltip');
    var hits = containerEl.querySelectorAll('.chart-hit');

    hits.forEach(function (rect) {
      function showTip(evt) {
        var idx = Number(rect.getAttribute('data-idx'));
        var row = rows[idx];
        if (!row || !tooltip) return;

        if (mode === 'assets') {
          tooltip.innerHTML =
            '<strong>' + row.year + '년차 자산 비교</strong><br>' +
            'DRIP ON: ' + UI.formatCurrency(row.dripOnAsset, currency, currency === 'USD' ? 0 : 0) + '<br>' +
            'DRIP OFF: ' + UI.formatCurrency(row.dripOffAsset, currency, 0) + '<br>' +
            '누적 원금: ' + UI.formatCurrency(row.principal, currency, 0);
        } else {
          tooltip.innerHTML =
            '<strong>' + row.year + '년차 세후 배당금</strong><br>' +
            'DRIP ON: 연 ' + UI.formatCurrency(row.dripOnAnnualNetDiv, currency, 0) +
            ' (월 ' + UI.formatCurrency(row.dripOnMonthlyNetDiv, currency, 0) + ')<br>' +
            'DRIP OFF: 연 ' + UI.formatCurrency(row.dripOffAnnualNetDiv, currency, 0) +
            ' (월 ' + UI.formatCurrency(row.dripOffMonthlyNetDiv, currency, 0) + ')';
        }

        tooltip.style.display = 'block';
        var bounds = containerEl.getBoundingClientRect();
        var clientX = evt.touches ? evt.touches[0].clientX : evt.clientX;
        var clientY = evt.touches ? evt.touches[0].clientY : evt.clientY;
        var left = clientX - bounds.left + 12;
        var top = clientY - bounds.top - 12;
        if (left + 210 > bounds.width) {
          left = Math.max(8, clientX - bounds.left - 210);
        }
        tooltip.style.left = left + 'px';
        tooltip.style.top = Math.max(8, top) + 'px';
      }

      rect.addEventListener('mousemove', showTip);
      rect.addEventListener('mouseenter', showTip);
      rect.addEventListener('touchstart', showTip, { passive: true });
      rect.addEventListener('mouseleave', function () {
        if (tooltip) tooltip.style.display = 'none';
      });
    });
  }

  function renderFearGreedGauge(containerEl, score) {
    if (!containerEl) return;
    var valid = score !== null && score !== undefined && Number.isFinite(Number(score));
    var val = valid ? Math.min(100, Math.max(0, Number(score))) : 50;
    // Angle from -90 deg (left, score 0) to +90 deg (right, score 100)
    var angleRad = ((val / 100) * 180 - 180) * (Math.PI / 180);
    var cx = 120;
    var cy = 110;
    var r = 82;
    var nx = cx + Math.cos(angleRad) * (r - 12);
    var ny = cy + Math.sin(angleRad) * (r - 12);

    containerEl.innerHTML =
      '<svg viewBox="0 0 240 132" role="img" aria-label="CNN 공포 탐욕 지수 게이지" style="max-width:240px;margin:0 auto">' +
        '<path d="M 38 110 A 82 82 0 0 1 202 110" fill="none" stroke="#e2e8f0" stroke-width="16" stroke-linecap="round"/>' +
        '<path d="M 38 110 A 82 82 0 0 1 107 29" fill="none" stroke="#059669" stroke-width="16" stroke-linecap="round"/>' +
        '<path d="M 107 29 A 82 82 0 0 1 133 29" fill="none" stroke="#f59e0b" stroke-width="16"/>' +
        '<path d="M 133 29 A 82 82 0 0 1 202 110" fill="none" stroke="#ef4444" stroke-width="16" stroke-linecap="round"/>' +
        '<line x1="' + cx + '" y1="' + cy + '" x2="' + nx.toFixed(1) + '" y2="' + ny.toFixed(1) + '" stroke="#0f172a" stroke-width="3.5" stroke-linecap="round"/>' +
        '<circle cx="' + cx + '" cy="' + cy + '" r="6" fill="#0f172a"/>' +
        '<text x="34" y="128" font-size="10" fill="#047857" font-weight="700">공포 0</text>' +
        '<text x="120" y="128" text-anchor="middle" font-size="11" fill="#0f172a" font-weight="800">' + (valid ? val.toFixed(1) + ' / 100' : '데이터 없음') + '</text>' +
        '<text x="206" y="128" text-anchor="end" font-size="10" fill="#b91c1c" font-weight="700">탐욕 100</text>' +
      '</svg>';
  }

  window.USStockCharts = {
    renderDividendChart: renderDividendChart,
    renderFearGreedGauge: renderFearGreedGauge
  };
})(window);
