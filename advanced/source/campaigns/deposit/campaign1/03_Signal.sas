/* TERM | maturing principal | 03_Signal.sas | 202611 */
/* Hash lookup and rolling changes between deposit transactions. */
proc sort data=ods.txn out=work.transactions;
 by cust_id txn_dt;
run;
data work.signal;
 if _n_=1 then do;
  declare hash rates(dataset:'ref.rates');
  rates.defineKey('product_id');
  rates.defineData('yield_rate');
  rates.defineDone();
 end;
 length product_id $8;
 retain inflow outflow n_txn;
 array recent[3] _temporary_;
 set work.transactions;
 by cust_id;
 if first.cust_id then do;
   inflow=0;
   outflow=0;
   n_txn=0;
   call missing(of recent[*]);
 end;
 product_id="&offer.";
 call missing(yield_rate);
 rc=rates.find();
 n_txn+1;
 recent[mod(n_txn-1,3)+1]=amount;
 if amount>0 then inflow+amount;
 else outflow+abs(amount);
 last_three=sum(of recent[*]);
 previous=lag(amount);
 if first.cust_id then previous=.;
 delta=amount-previous;
 net_flow=inflow-outflow;
 if last.cust_id then do;
  score=coalesce(yield_rate,0)*net_flow;
  output;
 end;
 keep cust_id score net_flow n_txn last_three delta;
run;
proc rank data=work.signal out=work.buckets groups=10 ties=low;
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
