    function dashboardEditor() {
      return {
        dashboardId: DASHBOARD_ID,
        name: DASHBOARD.name,
        locked: DASHBOARD.locked,
        preciseMode: DASHBOARD.preciseMode,
        // Der Schalter steht nur bei eingeschalteter breiter Darstellung im Formular; sonst bleibt der gespeicherte Wert.
        fourColumns: DASHBOARD.gridColumns === 4,
        fillGaps: DASHBOARD.fillGaps,
        legendAlign: DASHBOARD.legendAlign,
        periodNav: DASHBOARD.periodNav,
        links: DASHBOARD.links,
        saving: false,
        _navigating: false,
        savedMessage: '',

        linkTarget(key) { return LINK_TARGETS.find(target => target.key === key); },
        freeTargets() { return LINK_TARGETS.filter(target => !this.links.includes(target.key)); },
        linkCount() { return t('{count} von höchstens {max}', {count: this.links.length, max: LINKS_MAX}); },
        addLink(key) {
          if (this.links.length < LINKS_MAX) this.links.push(key);
          document.getElementById('dash-link-popover').classList.remove('open');
        },
        moveLink(index, step) {
          const [key] = this.links.splice(index, 1);
          this.links.splice(index + step, 0, key);
        },

        async save() {
          // Enter im Namensfeld ruft save() direkt auf, am gesperrten Knopf vorbei: ohne diesen Wächter entstanden bei
          // Doppel-Enter oder Enter plus Klick zwei Einträge.
          if (this.saving) return;
          if (!this.name.trim()) { appAlert(t('Bitte einen Namen für das Dashboard angeben.')); return; }
          this.saving = true;
          this.savedMessage = '';
          try {
            const url = this.dashboardId ? `${BASE}/dashboards/${this.dashboardId}/rename` : `${BASE}/dashboards`;
            const res = await fetch(url, {
              method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({name: this.name.trim()}),
            });
            if (!res.ok) {
              const err = await res.json().catch(() => ({}));
              appAlert(err.detail || t('Speichern fehlgeschlagen.'));
              return;
            }
            const data = await res.json();
            if (this.dashboardId) {
              const lockRes = await fetch(`${BASE}/dashboards/${this.dashboardId}/lock`, {
                method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({locked: this.locked}),
              });
              if (!lockRes.ok) { appAlert(t('Speichern der Fixierung fehlgeschlagen.')); return; }
              // Vor dem Präzisen Modus: dessen Umrechnung der Kachelgrößen richtet sich nach der Spaltenzahl.
              if (document.getElementById('dash-four-columns')) {
                const columnsRes = await fetch(`${BASE}/dashboards/${this.dashboardId}/grid-columns`, {
                  method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({grid_columns: this.fourColumns ? 4 : 3}),
                });
                if (!columnsRes.ok) { appAlert(t('Speichern der Spaltenzahl fehlgeschlagen.')); return; }
              }
              const preciseRes = await fetch(`${BASE}/dashboards/${this.dashboardId}/precise-mode`, {
                method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({precise_mode: this.preciseMode}),
              });
              if (!preciseRes.ok) { appAlert(t('Speichern des Präzisen Modus fehlgeschlagen.')); return; }
              const fillGapsRes = await fetch(`${BASE}/dashboards/${this.dashboardId}/fill-gaps`, {
                method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({fill_gaps: this.fillGaps}),
              });
              if (!fillGapsRes.ok) { appAlert(t('Speichern von "Lücken auffüllen" fehlgeschlagen.')); return; }
              const legendAlignRes = await fetch(`${BASE}/dashboards/${this.dashboardId}/legend-align`, {
                method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({legend_align: this.legendAlign}),
              });
              if (!legendAlignRes.ok) { appAlert(t('Speichern von "Legenden angleichen" fehlgeschlagen.')); return; }
              const periodNavRes = await fetch(`${BASE}/dashboards/${this.dashboardId}/period-nav`, {
                method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({period_nav: this.periodNav}),
              });
              if (!periodNavRes.ok) { appAlert(t('Speichern der Zeitraum-Navigation fehlgeschlagen.')); return; }
              const linksRes = await fetch(`${BASE}/dashboards/${this.dashboardId}/links`, {
                method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({links: this.links}),
              });
              if (!linksRes.ok) { appAlert(t('Speichern der verknüpften Dashboards fehlgeschlagen.')); return; }
            }
            this._navigating = true;  // der Knopf bleibt bis zum Seitenwechsel gesperrt (Code-Review F-N6)
            window.location.href = this.dashboardId ? `${BASE}/dashboards/${this.dashboardId}` : `${BASE}/dashboards/${data.id}`;
          } catch (error) {
            // Netzwerkfehler: fetch() wirft nur dann; sonst bliebe nur der wieder freigegebene Knopf als Hinweis.
            appAlert(t('Speichern fehlgeschlagen.'));
          } finally {
            if (!this._navigating) this.saving = false;
          }
        },


        async deleteDashboard() {
          if (!await appConfirm(t('Dieses Dashboard wirklich löschen? Die Kachel-Anordnung geht verloren — die zugrunde liegenden Charts und Tabellen bleiben erhalten und lassen sich jederzeit auf einem anderen Dashboard neu anheften.'), {danger: true})) return;
          let res;
          try {
            res = await fetch(`${BASE}/dashboards/${this.dashboardId}/delete`, {method: 'POST'});
          } catch (error) {
            // Netzwerkfehler: fetch() wirft dann; sonst bliebe die Meldung aus (Code-Review F-N7).
            appAlert(t('Löschen fehlgeschlagen.'));
            return;
          }
          if (res.ok) {
            window.location.href = `${BASE}/dashboards`;
          } else {
            appAlert(t('Löschen fehlgeschlagen.'));
          }
        },
      };
    }
