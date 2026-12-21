/* SAVER | mean daily balance | 03_Signal.sas | 202611 */
/* Build a monthly pivot, then match-merge the previous campaign. */
proc sql;
 create table work.monthly as
 select cust_id,
        month(balance_dt) as mo,
        mean(closing_bal) as mean_bal
 from ods.daily_balance
 where year(balance_dt)=year("&asof."d)
 group by cust_id,calculated mo
 order by cust_id,calculated mo;
quit;
proc transpose data=work.monthly
 out=work.pivot prefix=m_;
 by cust_id;
 id mo;
 var mean_bal;
run;
proc sort data=hist.activity_&prior. out=work.prior_events nodupkey;
 by cust_id;
run;
data work.signal;
 merge work.pivot(in=has_bal drop=_name_)
       work.prior_events(in=has_old rename=(events=old_count));
 by cust_id;
 if has_bal;
 array balances[12] m_1-m_12;
 active_months=n(of balances[*]);
 missing_months=nmiss(of balances[*]);
 total=sum(of balances[*]);
 avg_bal=mean(of balances[*]);
 volatility=std(of balances[*]);
 retain source_label 'PIVOT';
 do idx=1 to dim(balances);
  if balances[idx]<0 then balances[idx]=0;
 end;
 if has_old then score=avg_bal/(1+max(old_count,0));
 else score=avg_bal;
 if active_months<2 then score=0;
 keep cust_id score volatility active_months missing_months;
run;
proc rank data=work.signal out=work.buckets groups=5;
 var score;
 ranks decile;
run;

/* Reconcile this step by decile before downstream selection. */
proc sql;
 create table work.audit_03_signal as
 select decile,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(score)) as missing_measure,
        sum(score) as total_measure,
        min(score) as low_measure,
        max(score) as high_measure,
        avg(score) as avg_measure,
        std(score) as sd_measure
 from work.buckets
 group by decile
 order by decile;
quit;
proc print data=work.audit_03_signal noobs;
 var decile row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
